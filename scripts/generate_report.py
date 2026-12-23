#!/usr/bin/env python3
"""Daily Storm Creek OCR accuracy report, built from the tracker workbook (.xlsx export).

Usage:
    python3 -I generate_report.py <tracker.xlsx> <output.md> [--notes notes.md]

The report covers the latest date in "Live Orders". --notes inserts a hand-written
analysis section under the headline. Needs openpyxl.
"""
import argparse
import datetime
import re
from collections import Counter, defaultdict

import openpyxl

WINDOW = 10        # working days in each comparison window
MIN_ORDERS = 15    # account needs this many orders in the current window to be ranked
OCR = {"OCR Issue", "OCR / Email Format"}

# Applied to each clause of a reviewer comment on an OCR-tagged order.
THEMES = [
    ("Account number", r"account (number|was|no)|wrong account|incorrect account"),
    ("Line / part ID / product ID", r"part ?id|product id|product code|item code|\blines?\b(?! ?2)|line record|product details|"
                                    r"\d{4}[A-Z]? was not captured|system captur\w+ \d{4}|products? w(as|ere) (not )?captured|not captured for item"),
    ("Order type (incl. PSST)", r"order type|order as|\bpsst\b"),
    ("Ship method / carrier / ship acct", r"ship(ping)? method|carrier|shipping (account )?id|next day|2nd day|3 day|ground|shipper"),
    ("Reporting group (RG)", r"\brg\b|report(ing)? group"),
    ("STC", r"\bstc\b"),
    ("Ship-to / address / company", r"ship ?(to|2)\b(?! date)|address|company name"),
    ("PO total / free freight (FF)", r"po total|\bff\b"),
    ("PO number", r"po (number|no\b)"),
    ("Quantity", r"quantity|quatity|\bqty\b"),
    ("Color / size", r"colou?r|\bsize\b|\d?XL\b|\bjet\b"),
    ("Preferred ship date", r"ship (to )?date"),
]
# Clauses describing a gap in the PO or catalogue, not an OCR miss.
NOT_OCR = r"not (been )?(provided|available|sure|specif|mention)|not have|(has|does) not|didn.t mention"


def load(path):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)

    def table(name):
        ws = wb[name]
        ws.reset_dimensions()
        it = ws.iter_rows(values_only=True)
        head = [str(h).strip() if h else "" for h in next(it)]
        return [dict(zip(head, r), row=i) for i, r in enumerate(it, 2)
                if len(r) > 1 and isinstance(r[1], datetime.datetime)]

    rows = table("Live Orders")
    auto = table("Fully Automated Order") if "Fully Automated Order" in wb.sheetnames else []
    for r in rows + auto:
        r["day"] = r["Date"].date()
        r["tag"] = (r.get("Issue related") or "").strip()
        r["acct"] = " ".join(str(r.get("Distributor") or "").split()) or "(blank)"
        r["txt"] = " ".join(str(r.get("AX Comments") or "").split())
    return rows, auto


def themes(txt):
    found = set()
    for clause in re.split(r"\s*(?<!\d)\d\s?[.),]\s*(?=[^\W\d]|\")|\.\s+|,\s+(?=\d\.|account)", txt):
        if re.search(NOT_OCR, clause, re.I):
            continue
        found |= {n for n, p in THEMES if re.search(p, clause, re.I)}
    return found or {"Other / unclear"}


def stats(rows):
    n = len(rows)
    c = Counter(r["tag"] for r in rows)
    ocr = sum(c[t] for t in OCR)
    return dict(n=n, ok=c["Accurate Orders"], ocr=ocr, po=c["PO Issue"], sc=c["Storm Creek Issue"],
                blank=c[""], acc=100 * c["Accurate Orders"] / n if n else 0,
                ocr_rate=100 * ocr / n if n else 0)


def tbl(head, body):
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + \
           ["| " + " | ".join(str(c).replace("|", "/") for c in r) + " |" for r in body] + [""]


def render(rows, auto, notes):
    days = sorted({r["day"] for r in rows})
    day = days[-1]
    cur_d, prev_d = set(days[-WINDOW:]), set(days[-2 * WINDOW:-WINDOW])
    cur = [r for r in rows if r["day"] in cur_d]
    prev = [r for r in rows if r["day"] in prev_d]
    today = [r for r in rows if r["day"] == day]
    T, C, P, A = map(stats, (today, cur, prev, rows))
    span = lambda s: f"{min(s):%b %d} to {max(s):%b %d}"

    out = [f"# Storm Creek OCR daily report: {day:%a %b %d, %Y}", ""]
    out += tbl(["", "Orders", "Order accuracy", "OCR error rate", "OCR", "PO", "Storm Creek", "Untagged"],
               [[lab, s["n"], f"{s['acc']:.1f}%", f"{s['ocr_rate']:.1f}%", s["ocr"], s["po"], s["sc"], s["blank"]]
                for lab, s in ((f"**{day:%b %d}**", T), (f"Last {WINDOW} working days ({span(cur_d)})", C),
                               (f"Previous {WINDOW} ({span(prev_d)})", P), (f"Since {days[0]:%b %d}", A))])
    out += ["Order accuracy = orders tagged Accurate / all orders logged. OCR error rate = orders tagged "
            "OCR Issue or OCR / Email Format / all orders logged. Untagged rows are mostly duplicates and rejected files.", ""]
    if notes:
        out += [notes.strip(), ""]

    out += [f"## Every flagged order on {day:%b %d}", ""]
    out += tbl(["Row", "Package", "Account", "Tag", "Reviewer comment"],
               [[r["row"], r["Message ID"], r["acct"], r["tag"] or "(untagged)", r["txt"]]
                for r in sorted(today, key=lambda r: (r["tag"] not in OCR, r["tag"])) if r["tag"] != "Accurate Orders"])

    out += ["## What the OCR gets wrong", "",
            "Themes are read from reviewer comments on OCR-tagged orders. One order can count in several.", ""]
    tc, tp = (Counter(t for r in s if r["tag"] in OCR for t in themes(r["txt"])) for s in (cur, prev))
    td = Counter(t for r in today if r["tag"] in OCR for t in themes(r["txt"]))
    out += tbl(["Theme", f"{day:%b %d}", f"Last {WINDOW} days", f"Previous {WINDOW}", "Change"],
               [[t, td[t], tc[t], tp[t], f"{tc[t] - tp[t]:+d}"]
                for t in sorted(set(tc) | set(tp), key=lambda t: (-tc[t], -tp[t]))])

    by = lambda s: {k: stats(v) for k, v in group(s).items()}
    bc, bp = by(cur), by(prev)
    out += ["## Account trend", "", f"Accounts with {MIN_ORDERS}+ orders in the last {WINDOW} working days, worst accuracy first.", ""]
    body = []
    for a, s in sorted(bc.items(), key=lambda x: x[1]["acc"]):
        if s["n"] < MIN_ORDERS or a == "(blank)":
            continue
        q = bp.get(a)
        body.append([a, s["n"], f"{s['acc']:.1f}%", f"{q['acc']:.1f}% ({q['n']})" if q else "none",
                     f"{s['acc'] - q['acc']:+.1f}" if q else "", s["ocr"], s["po"]])
    out += tbl(["Account", "Orders", "Accuracy", "Previous (orders)", "Change, pts", "OCR errors", "PO issues"], body)

    out += ["## Repeat OCR errors at smaller accounts", "",
            f"Accounts under {MIN_ORDERS} orders with 2+ OCR-tagged orders in the last {WINDOW} working days.", ""]
    g = group(cur)
    body = [[a, s["n"], s["ocr"], ", ".join(f"{t} ({k})" for t, k in Counter(
             t for r in g[a] if r["tag"] in OCR for t in themes(r["txt"])).most_common(3))]
            for a, s in sorted(bc.items(), key=lambda x: -x[1]["ocr"]) if s["n"] < MIN_ORDERS and s["ocr"] > 1]
    out += tbl(["Account", "Orders", "OCR errors", "Main themes"], body)

    out += ["## Daily trend", ""]
    out += tbl(["Date", "Orders", "Accuracy", "OCR error rate", "OCR", "PO", "Storm Creek"],
               [[f"{d:%a %b %d}", s["n"], f"{s['acc']:.1f}%", f"{s['ocr_rate']:.1f}%", s["ocr"], s["po"], s["sc"]]
                for d in days[-2 * WINDOW:] for s in [stats([r for r in rows if r["day"] == d])]])
    out += ["## By month", ""]
    months = sorted({(d.year, d.month) for d in days})
    out += tbl(["Month", "Orders", "Accuracy", "OCR error rate"],
               [[datetime.date(y, m, 1).strftime("%b %Y"), s["n"], f"{s['acc']:.1f}%", f"{s['ocr_rate']:.1f}%"]
                for y, m in months for s in [stats([r for r in rows if (r["day"].year, r["day"].month) == (y, m)])]])
    if auto:
        live = {r["Message ID"] for r in rows}
        both = sum(r["Message ID"] in live for r in auto)
        a, b = stats(auto), stats([r for r in auto if r["day"] == day])
        out += ["## Fully automated orders (separate tab)", "",
                f"{day:%b %d}: {b['ok']} of {b['n']} accurate. Since {min(r['day'] for r in auto):%b %d}: {a['ok']} of {a['n']} "
                f"accurate ({a['acc']:.1f}%), {a['ocr']} OCR error(s), {a['po']} PO issues. "
                f"{both} of the {a['n']} are also logged on Live Orders, so don't add the two together.", ""]
    return "\n".join(out)


def group(rows):
    g = defaultdict(list)
    for r in rows:
        g[r["acct"]].append(r)
    return g


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("xlsx")
    ap.add_argument("out")
    ap.add_argument("--notes")
    a = ap.parse_args()
    rows, auto = load(a.xlsx)
    notes = open(a.notes, encoding="utf-8").read() if a.notes else ""
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(render(rows, auto, notes))


if __name__ == "__main__":
    main()
