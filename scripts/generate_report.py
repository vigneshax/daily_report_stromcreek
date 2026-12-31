#!/usr/bin/env python3
"""
Generates the Storm Creek daily OCR accuracy/error report from a CSV export
of the "Live Orders" sheet in the tracker spreadsheet:
https://docs.google.com/spreadsheets/d/1SGFQmGZ59tKD4tdWKG3o1acZsZtZM85kN3sbUKUSGH4

Usage:
    python3 generate_report.py <live_orders.csv> <output_report.md>

Columns are read by name, so added or reordered columns are fine. Required:
Date, Processed By, Order Status, PO Number, Distributor, AX Comments,
Issue related. Rows without a date (unused numbered rows) are ignored, and so are
dated rows with no PO, status, comment or category (not filled in yet).
"""
import csv
import datetime
import re
import sys
from collections import Counter, defaultdict

ACCURATE = "Accurate Orders"
OCR = ("OCR Issue", "OCR / Email Format")

# Matched against reviewer comments; one order can carry several themes.
THEMES = {
    "Reporting Group (RG)": r"\bRG\b|report(ing)? group|\bAIM\b|facilis",
    "STC": r"\bSTC\b",
    "Account number": r"(?<!shipping )(?<!shipper )account (number|#|was|incorr?ect)|\bacct\b",
    "Shipping / shipper account ID": r"(shipping|shipper) (acc(oun)?t|number)",
    "Order type": r"order type",
    "Part ID / line record": r"part ?id|product id|line record|\bline was|lines? (was|were) not"
                             r"|created line|multiple lines|products? (details|code|was|were)"
                             r"|po requested (LH-|RL|\d{4})|\b(RL)?\d{4}\b[^.]*not captured",
    "Quantity": r"\bqty\b|quantity",
    "Color / size": r"colou?r|\bsize\b|\b\dXL\b",
    "Ship to / address": r"ship ?to\b|address",
    "Ship method": r"ship(ping)? ?method|carrier|next day|\bground\b|\d day",
    "PO number": r"\bpo (number|#)",
    "PO total / price": r"po total|price|pricing",
    "PO contact / email": r"po contact|contact email|po mail",
    "Ship date": r"ship ?date",
    "Company name": r"company name (was )?(not |i?n?corr?ect)",
}


def parse_date(s):
    m, d, y = s.strip().split("/")
    return datetime.date(int(y), int(m), int(d))


def load_rows(csv_path):
    with open(csv_path, newline="", encoding="utf-8") as f:
        dated = [r for r in csv.DictReader(f) if r["Date"].strip()]
    filled = ("PO Number", "Order Status", "AX Comments", "Issue related")
    rows = [r for r in dated if any(r[c].strip() for c in filled)]
    for r in rows:
        r["_date"] = parse_date(r["Date"])
        r["_issue"] = r["Issue related"].strip()
        r["_dist"] = " ".join(r["Distributor"].split()) or "(blank)"
        r["_comment"] = " ".join(r["AX Comments"].split())
    return rows, len(dated) - len(rows)


def themes_of(row):
    found = [n for n, p in THEMES.items() if re.search(p, row["_comment"], re.I)]
    return found or ["Other"]


def stats(rows):
    c = Counter(r["_issue"] for r in rows)
    n = len(rows)
    ocr = sum(c[k] for k in OCR)
    return dict(n=n, acc=c[ACCURATE], ocr=ocr, po=c["PO Issue"],
                sc=c["Storm Creek Issue"], blank=c[""],
                acc_pct=100 * c[ACCURATE] / n if n else 0,
                ocr_pct=100 * ocr / n if n else 0)


def table(out, head, body):
    out.append("| " + " | ".join(head) + " |")
    out.append("|" + "---|" * len(head))
    out.extend("| " + " | ".join(str(c).replace("|", "/") for c in b) + " |" for b in body)
    out.append("")


def stat_row(label, s):
    return [label, s["n"], s["acc"], f"{s['acc_pct']:.1f}%", s["ocr"],
            f"{s['ocr_pct']:.1f}%", s["po"], s["sc"], s["blank"]]


STAT_HEAD = ["Orders", "Accurate", "Accuracy", "OCR errors", "OCR error rate",
             "PO issue", "Storm Creek issue", "Uncategorized"]


def render(rows, empty, run_date):
    by_day = defaultdict(list)
    for r in rows:
        by_day[r["_date"]].append(r)
    days = sorted(by_day)
    pick = lambda ds: [r for d in ds for r in by_day[d]]
    is_ocr = lambda r: r["_issue"] in OCR
    latest = days[-1]
    day = by_day[latest]
    last5, prev20 = days[-5:], days[-25:-5]
    out = [f"# Storm Creek OCR Daily Report: {run_date}", "",
           f"Latest logged day: **{latest}**. Source: Live Orders tab, {len(rows)} orders, "
           f"{days[0]} to {latest}.", "",
           "Accuracy = orders marked \"Accurate Orders\" / all logged orders. "
           "OCR errors = \"OCR Issue\" + \"OCR / Email Format\". "
           "Uncategorized = blank category, mostly rejected files.", "",
           *([f"Left out: {empty} dated rows with no order details filled in.", ""] if empty else []),
           "<!-- ANALYSIS -->", "", "## Scorecard", ""]
    table(out, ["Period"] + STAT_HEAD, [
        stat_row(f"Latest day ({latest})", stats(day)),
        stat_row(f"Last 5 logged days ({last5[0]} on)", stats(pick(last5))),
        stat_row("20 logged days before that", stats(pick(prev20))),
        stat_row("All time", stats(rows))])

    out += ["## Daily trend (last 15 logged days)", ""]
    table(out, ["Date"] + STAT_HEAD, [stat_row(d, stats(by_day[d])) for d in days[-15:]])

    out += ["## Monthly trend", ""]
    months = defaultdict(list)
    for r in rows:
        months[r["_date"].strftime("%Y-%m")].append(r)
    table(out, ["Month"] + STAT_HEAD, [stat_row(m, stats(months[m])) for m in sorted(months)])

    out += ["## OCR error categories", "",
            "Themes are matched from reviewer comments; one order can count in several.", ""]
    count = lambda rs: Counter(t for r in rs if is_ocr(r) for t in themes_of(r))
    a, b = pick(last5), pick(prev20)
    cd, ca, cb = count(day), count(a), count(b)
    table(out, ["Theme", "Latest day", "Last 5 days", "Last 5 days, per 100 orders",
                "Prior 20 days", "Prior 20 days, per 100 orders"],
          [[t, cd[t], ca[t], f"{100 * ca[t] / len(a):.2f}", cb[t],
            f"{100 * cb[t] / max(len(b), 1):.2f}"]
           for t in sorted(set(ca) | set(cb), key=lambda t: (-ca[t], -cb[t]))])

    out += ["## Accounts with the most OCR errors (last 25 logged days)", ""]
    accts = defaultdict(list)
    for r in a + b:
        accts[r["_dist"]].append(r)
    in5 = Counter(r["_dist"] for r in a if is_ocr(r))
    body = []
    for name, rs in accts.items():
        s = stats(rs)
        if s["ocr"] >= 3:
            top = ", ".join(f"{t} ({n})" for t, n in count(rs).most_common(3))
            body.append((s["ocr"], [name, s["n"], s["ocr"], f"{s['ocr_pct']:.1f}%",
                                    in5[name], f"{s['acc_pct']:.1f}%", top]))
    body.sort(key=lambda x: (-x[0], x[1][0]))
    table(out, ["Account", "Orders", "OCR errors", "OCR error rate",
                "of which last 5 days", "Accuracy", "Main themes"], [x[1] for x in body[:15]])

    ppc = lambda rs: sum("not available in ppc" in r["_comment"].lower() for r in rs)
    noflag = lambda rs: sum(bool(re.search(r"unn?ec\w* .*flag", r["_comment"], re.I))
                            for r in rs)
    out += ["## Other signals", ""]
    table(out, ["Signal", "Latest day", "Last 5 days", "Prior 20 days"], [
        ["Comments saying an item or color is not available in PPC", ppc(day), ppc(a), ppc(b)],
        ["Comments noting an unnecessary flag", noflag(day), noflag(a), noflag(b)]])

    out += [f"## Every non-accurate order on {latest}", ""]
    table(out, ["Sr No", "PO", "Account", "Category", "Status", "Reviewer comment"],
          [[r["Sr No"], r["PO Number"].strip(), r["_dist"], r["_issue"] or "(blank)",
            r["Order Status"], r["_comment"]] for r in day if r["_issue"] != ACCURATE])

    out += ["## Orders by reviewer (last 5 logged days)", "",
            "Who logged the errors, not who caused them: these are OCR misses.", ""]
    rev = defaultdict(list)
    for r in a:
        rev[r["Processed By"].strip() or "(blank)"].append(r)
    table(out, ["Reviewer", "Orders", "Orders logged with OCR errors"],
          [[k, len(v), stats(v)["ocr"]] for k, v in sorted(rev.items(), key=lambda x: -len(x[1]))])
    return "\n".join(out)


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(1)
    report = render(*load_rows(sys.argv[1]), datetime.date.today().isoformat())
    with open(sys.argv[2], "w", encoding="utf-8") as f:
        f.write(report)
    print(f"Wrote report to {sys.argv[2]}")


if __name__ == "__main__":
    main()
