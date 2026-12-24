#!/usr/bin/env python3
"""
Generate the Storm Creek daily OCR accuracy report from an .xlsx export of the
tracker spreadsheet (all tabs export at full fidelity in that format).

Usage:
    python3 -I generate_report.py <tracker.xlsx> <output.md> [notes.md]

notes.md, if given, is inserted after the headline (hand-written findings).
The report covers the latest date in "Live Orders". Requires openpyxl.
"""
import re
import sys
from collections import Counter, defaultdict

import openpyxl

ACC, PO, SC = "Accurate Orders", "PO Issue", "Storm Creek Issue"
OCR = ("OCR Issue", "OCR / Email Format")
WINDOW = 10  # logged days per comparison window

# One order can match several themes. Matched against reviewer free text (typos included).
THEMES = {
    "Reporting group (RG)": r"\brg\b|report(ing)? group",
    "STC": r"\bstc\b",
    "Account number": r"acc?ount\s+num|distributor acc?ount|customer (number|account)|acct",
    "Shipping account ID": r"shipping acc?ount|shipper|account id",
    "Order type": r"order type",
    "Ship method / carrier": r"ship(ping)? ?method|carrier|ground|next day|\d ?day|\bpsst\b",
    "Ship-to / address": r"ship ?to\b|address|second ?line",
    "Line / part ID / product": r"part ?id|\bline\b(?! ?qty)|line record|product (id|code|detail)|item .*not captured|"
                                r"requested .*(captur|created)|\d{4}s? (was )?not captured|sku",
    "Quantity": r"\bqty\b|quantity",
    "Color / size": r"colou?r|\bsize",
    "PO number": r"po ?(number|#)",
    "PO total / price": r"po total|pric(e|ing)|discount",
    "Ship date": r"ship ?date|in.?hands",
    "PO contact / email": r"po contact|e-?mail|contact",
}


def load(path):
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)

    def tab(name):
        it = wb[name].iter_rows(values_only=True)
        head = [str(c or "").strip() for c in next(it)]
        out = []
        for r in it:
            d = dict(zip(head, r))
            if hasattr(d.get("Date"), "date"):
                d["d"] = d["Date"].date()
                d["issue"] = re.sub(r"\s+", " ", str(d.get("Issue related") or "")).strip()
                d["c"] = re.sub(r"\s+", " ", str(d.get("AX Comments") or "")).strip()
                d["dist"] = re.sub(r"\s+", " ", str(d.get("Distributor") or "")).strip()
                out.append(d)
        return out
    return tab("Live Orders"), tab("Fully Automated Order")


def themes(r):
    return [n for n, p in THEMES.items() if re.search(p, r["c"], re.I)] or ["Other / unclear"]


def is_ocr(r):
    return r["issue"] in OCR


def pct(a, b):
    return f"{a / b * 100:.1f}%" if b else "n/a"


def stats(rows):
    c = Counter(r["issue"] for r in rows)
    return dict(n=len(rows), acc=c[ACC], ocr=sum(c[o] for o in OCR), po=c[PO], sc=c[SC],
                none=len(rows) - c[ACC] - c[PO] - c[SC] - sum(c[o] for o in OCR))


def table(head, rows):
    esc = lambda x: str(x).replace("|", "\\|")
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + \
           ["| " + " | ".join(esc(c) for c in r) + " |" for r in rows] + [""]


def stat_row(label, s):
    return [label, s["n"], s["acc"], pct(s["acc"], s["n"]), s["ocr"], pct(s["ocr"], s["n"]), s["po"], s["sc"], s["none"]]


def fmt(v):
    if hasattr(v, "strftime"):
        return "(date in PO cell)"
    return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v if v is not None else "")


def render(rows, auto, notes=""):
    days = sorted({r["d"] for r in rows})
    day = days[-1]
    cur, prev = set(days[-WINDOW - 1:-1]), set(days[-2 * WINDOW - 1:-WINDOW - 1])
    today = [r for r in rows if r["d"] == day]
    C, P = [r for r in rows if r["d"] in cur], [r for r in rows if r["d"] in prev]
    t, c, p, a = stats(today), stats(C), stats(P), stats(rows)
    HEAD = ["Period", "Orders", "Accurate", "Accuracy", "OCR errors", "OCR error rate", "PO issues", "Storm Creek", "No verdict"]
    o = [f"# Storm Creek OCR Daily Report: {day}", "",
         f"Source: Live Orders tab, {len(rows):,} orders, {days[0]} to {day}.", "", "## Headline", ""]
    o += table(HEAD, [stat_row(f"**{day}**", t), stat_row(f"Prior {WINDOW} logged days", c),
                      stat_row(f"{WINDOW} logged days before that", p), stat_row("All since " + str(days[0]), a)])
    o += ["Accuracy = Accurate Orders / all logged orders (same definition as earlier reports). "
          "\"No verdict\" rows are mostly rejected or duplicate files and count against accuracy. "
          "OCR errors include \"OCR / Email Format\".", ""]
    if notes:
        o += [notes.strip(), ""]

    tt, ct, pt = (Counter(x for r in s if is_ocr(r) for x in themes(r)) for s in (today, C, P))
    o += ["## OCR error categories", "", "From reviewer comments; one order can count in more than one category.", ""]
    o += table(["Category", str(day), f"Prior {WINDOW} days: total", "Per day", f"{WINDOW} days before that"],
               [[k, tt[k], ct[k], f"{ct[k] / len(cur):.1f}", pt[k]]
                for k in sorted(set(tt) | set(ct) | set(pt), key=lambda k: (-tt[k] - ct[k], k))])

    o += ["## Accounts", "", f"Last {WINDOW + 1} logged days including {day}, accounts with 2 or more OCR errors, most errors first. "
          "\"Before\" is the 10 logged days before that.", ""]
    names = {}
    g, gp = defaultdict(list), defaultdict(list)
    for r in C + today:
        names.setdefault(r["dist"].lower(), r["dist"])
        g[r["dist"].lower()].append(r)
    for r in P:
        gp[r["dist"].lower()].append(r)
    acct = []
    for k, rs in g.items():
        s, b = stats(rs), stats(gp[k])
        if k and s["ocr"] >= 2:
            top = Counter(x for r in rs if is_ocr(r) for x in themes(r)).most_common(3)
            acct.append((s["ocr"], [names[k], s["n"], pct(s["acc"], s["n"]), s["ocr"], pct(s["ocr"], s["n"]),
                                    pct(b["ocr"], b["n"]) + f" ({b['ocr']}/{b['n']})",
                                    ", ".join(f"{x} {n}" for x, n in top)]))
    acct.sort(key=lambda x: (-x[0], x[1][1]))
    o += table(["Account", "Orders", "Accuracy", "OCR errors", "OCR error rate", "Before", "Main causes"], [x[1] for x in acct])

    o += ["## Weekly trend", ""]
    wk = defaultdict(list)
    for r in rows:
        wk[r["d"].isocalendar()[:2]].append(r)
    o += table(["Week of"] + HEAD[1:], [stat_row(min(r["d"] for r in v), stats(v)) for _, v in sorted(wk.items())])
    o += [f"## Daily trend, last {WINDOW + 1} logged days", ""]
    o += table(["Date"] + HEAD[1:], [stat_row(d, stats([r for r in rows if r["d"] == d])) for d in days[-WINDOW - 1:]])

    o += ["## Fully automated orders (no review)", ""]
    ad = [r for r in auto if r["d"] == day]
    x, y = stats(ad), stats(auto)
    o += [f"- {day}: {x['acc']}/{x['n']} accurate, {x['ocr']} OCR errors.",
          f"- Since {min(r['d'] for r in auto)}: {y['acc']}/{y['n']} accurate ({pct(y['acc'], y['n'])}), "
          f"{y['ocr']} OCR errors, {y['po']} PO issues.",
          f"- Flagged but accurate: {sum(r['issue'] == ACC and str(r.get('Flagged')).lower() == 'yes' for r in auto)} "
          f"of {y['acc']} accurate orders.", ""]

    o += [f"## Every order with a problem on {day}", ""]
    o += table(["Row", "Batch", "Account", "PO", "TID", "Type", "Reviewer comment"],
               [[fmt(r["Sr No"]), fmt(r["Allotment"]), r["dist"], fmt(r["PO Number"]), fmt(r["TID"]),
                 r["issue"] or fmt(r["Order Status"]) + ", no verdict", r["c"]] for r in today if r["issue"] != ACC])
    return "\n".join(o)


def main():
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    rows, auto = load(sys.argv[1])
    notes = open(sys.argv[3], encoding="utf-8").read() if len(sys.argv) == 4 else ""
    with open(sys.argv[2], "w", encoding="utf-8") as f:
        f.write(render(rows, auto, notes))
    print("Wrote", sys.argv[2])


if __name__ == "__main__":
    main()
