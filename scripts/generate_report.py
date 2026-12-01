#!/usr/bin/env python3
"""
Generates the Storm Creek daily OCR accuracy/error report from a CSV export
of the "Live Orders" sheet in the tracker spreadsheet:
https://docs.google.com/spreadsheets/d/1SGFQmGZ59tKD4tdWKG3o1acZsZtZM85kN3sbUKUSGH4

Usage:
    python3 generate_report.py <live_orders.csv> <output_report.md> [YYYY-MM-DD]

The optional date is the run date; the report focuses on the latest logged
day on or before it (defaults to today).

Required columns (extra columns are ignored):
Date, Processed By, Order Status, PO Number, Distributor, AX Comments,
Issue related. Optional: "Secondary Cat for OCR Issue".

Definitions
- Reviewed order: a row whose "Issue related" is filled in. Rows with it
  blank (e.g. duplicates, not yet reviewed) are excluded from accuracy.
- Accuracy: Accurate Orders / reviewed orders.
- OCR accuracy: share of reviewed orders with no app-attributable error
  ("OCR Issue" or "OCR / Email Format"). PO Issue and Storm Creek Issue are
  problems in the customer PO or on the client side, not the app.
"""
import csv
import re
import sys
import datetime
from collections import Counter, defaultdict

ACCURATE = "Accurate Orders"
APP_ISSUES = ("OCR Issue", "OCR / Email Format")
OTHER_ISSUES = ("PO Issue", "Storm Creek Issue")

# Canonical sub-categories. Reviewer-entered "Secondary Cat for OCR Issue" is
# normalized to these; when it is blank, the AX comment is matched instead.
SUBCAT_NORMALIZE = {
    "product color": "Product Color",
    "product colour": "Product Color",
    "product size": "Product Size",
    "product code": "Product Code / Part ID",
    "line/part id issue": "Line / Part ID",
    "line / part id issue": "Line / Part ID",
    "account number": "Account Number",
    "shipping method": "Shipping Method / Carrier",
    "rg/stc": "Reporting Group / STC",
    "shipping details": "Ship To / Address",
    "shipping address": "Ship To / Address",
    "dropship address": "Ship To / Address",
    "order type": "Order Type",
    "po number": "PO Number",
    "po total": "PO Total",
    "quantity": "Quantity",
    "product proof": "Product Proof",
    "not available in ppc": "Not available in PPC",
    "product unavailable in ppc": "Not available in PPC",
    "rg & stc": "Reporting Group / STC",
    "po contact": "PO Contact / Email",
    "account numbe (not listed)": "Account Number",
    "shipper number": "Account Number",
    "shipping account": "Account Number",
    "split ship address": "Ship To / Address",
    "split ship": "Ship To / Address",
    "qty": "Quantity",
}

SUBCAT_PATTERNS = [
    ("Reporting Group / STC", r"\bSTC\b|state to credit|reporting group|\bRG\b|\bAIM\b|facilis"),
    ("Account Number", r"account (number|no|id)|acct|shipper number|shipper account"),
    ("Shipping Method / Carrier", r"ship(ping)? method|carrier|\bFF\b|ship via"),
    ("Order Type", r"order type"),
    ("PO Total", r"po total"),
    ("PO Number", r"po number|po ?#"),
    ("Company Name", r"company name"),
    ("Ship To / Address", r"ship ?to|shipping address|address|pickup"),
    ("PO Contact / Email", r"po contact|contact email|po mail"),
    ("Line / Part ID", r"part ?id|lines? (was|were) not captured|new lines?|line was not"),
    ("Product Code / Part ID", r"product id|product code|\bsku\b|item \d+.*not available"),
    ("Product Color", r"colou?r|shade|\b(navy|black|gray|grey|blue|green|orange)\b"),
    ("Product Size", r"\bsize\b|\b[23]?XL\b"),
    ("Quantity", r"\bqty\b|quantity"),
    ("Not available in PPC", r"not available in ppc|hangtag"),
]


def parse_date(s):
    try:
        m, d, y = s.strip().split("/")
        return datetime.date(int(y), int(m), int(d))
    except ValueError:
        return None


def subcategory(row):
    sec = (row.get("Secondary Cat for OCR Issue") or "").strip()
    if sec and sec.lower() != ACCURATE.lower():
        return SUBCAT_NORMALIZE.get(re.sub(r"\s+", " ", sec.lower()), sec.title())
    c = row.get("AX Comments") or ""
    for name, pat in SUBCAT_PATTERNS:
        if re.search(pat, c, re.IGNORECASE):
            return name
    return "Other / unclassified"


def load_rows(csv_path):
    out = []
    with open(csv_path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            d = parse_date(r.get("Date") or "")
            if not d:
                continue
            r["_date"] = d
            r["_cat"] = (r.get("Issue related") or "").strip()
            r["_dist"] = (r.get("Distributor") or "").strip()
            r["_sub"] = subcategory(r) if r["_cat"] and r["_cat"] != ACCURATE else ""
            out.append(r)
    return out


def stats(recs):
    rev = [r for r in recs if r["_cat"]]
    n = len(rev)
    acc = sum(1 for r in rev if r["_cat"] == ACCURATE)
    app = sum(1 for r in rev if r["_cat"] in APP_ISSUES)
    c = Counter(r["_cat"] for r in rev)
    return dict(
        logged=len(recs), reviewed=n, accurate=acc, app=app,
        ocr=c["OCR Issue"], email=c["OCR / Email Format"],
        po=c["PO Issue"], sc=c["Storm Creek Issue"],
        acc_pct=acc / n * 100 if n else 0.0,
        ocr_pct=(n - app) / n * 100 if n else 0.0,
    )


def pct(x):
    return f"{x:.1f}%"


def delta(a, b):
    d = a - b
    return f"{'+' if d >= 0 else ''}{d:.1f} pts"


def render_report(rows, run_date):
    days = sorted({r["_date"] for r in rows if r["_date"] <= run_date})
    if not days:
        return f"# Storm Creek OCR Daily Report — {run_date}\n\nNo logged orders on or before this date.\n"
    by_day = defaultdict(list)
    for r in rows:
        by_day[r["_date"]].append(r)

    day = days[-1]
    prev7 = days[-8:-1]           # the 7 logged days before the report day
    last7 = days[-7:]             # report day + 6 before
    prior7 = days[-14:-7]
    last30 = days[-30:]

    def recs(ds):
        return [r for d in ds for r in by_day[d]]

    t = stats(by_day[day])
    s7 = stats(recs(prev7))
    s30 = stats(recs(last30))
    sall = stats(recs(days))

    L = []
    L.append(f"# Storm Creek OCR Daily Report — {run_date}")
    L.append("")
    L.append(f"Report day: **{day}** (latest logged day). Source: Live Orders sheet, "
             f"{sall['logged']} rows logged {days[0]} → {days[-1]}.")
    if day != run_date - datetime.timedelta(days=1) and day != run_date:
        L.append("")
        L.append(f"> Note: no rows logged for the day before this run; reporting the most recent logged day ({day}).")
    L.append("")

    # ---- Headline
    L.append("## Headline")
    L.append("")
    L.append("| Metric | Report day | Prior 7 logged days | Last 30 logged days | All time |")
    L.append("|---|---|---|---|---|")
    L.append(f"| Orders reviewed | {t['reviewed']} | {s7['reviewed']} | {s30['reviewed']} | {sall['reviewed']} |")
    L.append(f"| Overall accuracy | **{pct(t['acc_pct'])}** | {pct(s7['acc_pct'])} | {pct(s30['acc_pct'])} | {pct(sall['acc_pct'])} |")
    L.append(f"| OCR accuracy (no app error) | **{pct(t['ocr_pct'])}** | {pct(s7['ocr_pct'])} | {pct(s30['ocr_pct'])} | {pct(sall['ocr_pct'])} |")
    L.append(f"| App errors (OCR + Email Format) | {t['app']} | {s7['app']} | {s30['app']} | {sall['app']} |")
    L.append(f"| PO Issue | {t['po']} | {s7['po']} | {s30['po']} | {sall['po']} |")
    L.append(f"| Storm Creek Issue | {t['sc']} | {s7['sc']} | {s30['sc']} | {sall['sc']} |")
    L.append("")
    L.append(f"- Report day vs prior 7 days: overall {delta(t['acc_pct'], s7['acc_pct'])}, "
             f"OCR {delta(t['ocr_pct'], s7['ocr_pct'])}.")
    L.append("")

    # ---- Report-day errors
    flagged = [r for r in by_day[day] if r["_cat"] and r["_cat"] != ACCURATE]
    L.append(f"## Errors on {day}")
    L.append("")
    if not flagged:
        L.append("No flagged orders.")
    else:
        sub_c = Counter((r["_cat"], r["_sub"]) for r in flagged)
        L.append("| Category | Sub-category | Orders |")
        L.append("|---|---|---|")
        for (cat, sub), n in sorted(sub_c.items(), key=lambda kv: (kv[0][0] not in APP_ISSUES, -kv[1])):
            L.append(f"| {cat} | {sub} | {n} |")
        L.append("")
        app_rows = [r for r in flagged if r["_cat"] in APP_ISSUES]
        if app_rows:
            L.append("**App-attributable errors (to fix):**")
            L.append("")
            L.append("| Distributor | PO | Sub-category | Reviewer comment |")
            L.append("|---|---|---|---|")
            for r in sorted(app_rows, key=lambda r: (r["_sub"], r["_dist"])):
                cm = re.sub(r"\s+", " ", r.get("AX Comments") or "").replace("|", "/")[:180]
                L.append(f"| {r['_dist']} | {r.get('PO Number','')} | {r['_sub']} | {cm} |")
    L.append("")

    # ---- Daily trend
    L.append("## Daily trend (last 15 logged days)")
    L.append("")
    L.append("| Date | Reviewed | Accuracy | OCR accuracy | OCR | Email Fmt | PO | Storm Creek |")
    L.append("|---|---|---|---|---|---|---|---|")
    for d in days[-15:]:
        s = stats(by_day[d])
        L.append(f"| {d} | {s['reviewed']} | {pct(s['acc_pct'])} | {pct(s['ocr_pct'])} | "
                 f"{s['ocr']} | {s['email']} | {s['po']} | {s['sc']} |")
    L.append("")

    # ---- Weekly trend
    L.append("## Weekly trend")
    L.append("")
    L.append("| Week starting | Reviewed | Accuracy | OCR accuracy | App errors | PO Issue |")
    L.append("|---|---|---|---|---|---|")
    weeks = defaultdict(list)
    for d in days:
        weeks[d - datetime.timedelta(days=d.weekday())].append(d)
    for w in sorted(weeks):
        s = stats(recs(weeks[w]))
        L.append(f"| {w} | {s['reviewed']} | {pct(s['acc_pct'])} | {pct(s['ocr_pct'])} | {s['app']} | {s['po']} |")
    L.append("")

    # ---- Sub-category trend
    def subs(ds, cats):
        return Counter(r["_sub"] for r in recs(ds) if r["_cat"] in cats)
    a7, p7 = subs(last7, APP_ISSUES), subs(prior7, APP_ISSUES)
    L.append("## App-error categories: last 7 vs prior 7 logged days")
    L.append("")
    L.append(f"Window: {last7[0]} → {last7[-1]} vs {prior7[0] if prior7 else '-'} → {prior7[-1] if prior7 else '-'}.")
    L.append("")
    L.append("| Sub-category | Last 7 | Prior 7 | Change |")
    L.append("|---|---|---|---|")
    for k in sorted(set(a7) | set(p7), key=lambda k: (-a7[k], -p7[k])):
        ch = a7[k] - p7[k]
        L.append(f"| {k} | {a7[k]} | {p7[k]} | {'+' if ch > 0 else ''}{ch} |")
    L.append("")
    po7 = subs(last7, ("PO Issue",))
    if po7:
        L.append("PO-side issues, last 7 days (not app bugs, but useful for rules/escalation): "
                 + ", ".join(f"{k} {v}" for k, v in po7.most_common(6)) + ".")
        L.append("")

    # ---- Accounts
    def dist_stats(ds):
        g = defaultdict(list)
        for r in recs(ds):
            if r["_dist"]:
                g[r["_dist"]].append(r)
        return {k: stats(v) for k, v in g.items()}
    d14 = dist_stats(days[-14:])
    dl7, dp7 = dist_stats(last7), dist_stats(prior7)

    L.append("## Accounts needing attention (last 14 logged days, ≥10 reviewed orders)")
    L.append("")
    L.append("| Distributor | Reviewed | OCR accuracy | App errors | Overall accuracy | OCR acc. last 7 | OCR acc. prior 7 |")
    L.append("|---|---|---|---|---|---|---|")
    worst = sorted([(k, v) for k, v in d14.items() if v["reviewed"] >= 10 and v["app"] > 0],
                   key=lambda kv: (kv[1]["ocr_pct"], -kv[1]["app"]))[:12]
    for k, v in worst:
        a = pct(dl7[k]["ocr_pct"]) if k in dl7 and dl7[k]["reviewed"] else "-"
        b = pct(dp7[k]["ocr_pct"]) if k in dp7 and dp7[k]["reviewed"] else "-"
        L.append(f"| {k} | {v['reviewed']} | {pct(v['ocr_pct'])} | {v['app']} | {pct(v['acc_pct'])} | {a} | {b} |")
    L.append("")

    # Recurring offenders: app errors on >=3 distinct days in last 7
    hit_days = defaultdict(set)
    hit_subs = defaultdict(Counter)
    for r in recs(last7):
        if r["_cat"] in APP_ISSUES and r["_dist"]:
            hit_days[r["_dist"]].add(r["_date"])
            hit_subs[r["_dist"]][r["_sub"]] += 1
    rec_off = sorted([(k, len(v)) for k, v in hit_days.items() if len(v) >= 3], key=lambda kv: -kv[1])
    L.append("## Recurring accounts (app errors on 3+ of the last 7 logged days)")
    L.append("")
    if rec_off:
        L.append("| Distributor | Days with app errors | Errors | Top sub-categories |")
        L.append("|---|---|---|---|")
        for k, n in rec_off:
            L.append(f"| {k} | {n} | {sum(hit_subs[k].values())} | "
                     + ", ".join(f"{s} ({c})" for s, c in hit_subs[k].most_common(3)) + " |")
    else:
        L.append("None this week.")
    L.append("")

    # ---- Associates (reviewers), last 7
    L.append("## Reviewer volume & flag rate (last 7 logged days)")
    L.append("")
    L.append("| Processed By | Reviewed | Accuracy | App errors flagged |")
    L.append("|---|---|---|---|")
    g = defaultdict(list)
    for r in recs(last7):
        if (r.get("Processed By") or "").strip():
            g[r["Processed By"].strip()].append(r)
    for k, v in sorted(g.items(), key=lambda kv: -len(kv[1])):
        s = stats(v)
        L.append(f"| {k} | {s['reviewed']} | {pct(s['acc_pct'])} | {s['app']} |")
    L.append("")

    # ---- Auto-generated focus list
    L.append("## Where improvement is needed (auto-generated)")
    L.append("")
    i = 1
    for k, n in a7.most_common(3):
        L.append(f"{i}. **{k}** — {n} app errors in the last 7 days ({'+' if n - p7[k] >= 0 else ''}{n - p7[k]} vs prior 7).")
        i += 1
    rising = [(k, a7[k] - p7[k]) for k in a7 if a7[k] - p7[k] >= 3 and k not in dict(a7.most_common(3))]
    for k, ch in sorted(rising, key=lambda kv: -kv[1]):
        L.append(f"{i}. **{k} is rising** — {a7[k]} vs {p7[k]} the week before.")
        i += 1
    for k, n in rec_off[:3]:
        L.append(f"{i}. **{k}** — app errors on {n} of the last 7 days; mostly "
                 + ", ".join(s for s, _ in hit_subs[k].most_common(2)) + ".")
        i += 1
    L.append("")
    return "\n".join(L)


def main():
    if len(sys.argv) not in (3, 4):
        print(__doc__)
        sys.exit(1)
    csv_path, out_path = sys.argv[1], sys.argv[2]
    run_date = (datetime.date.fromisoformat(sys.argv[3]) if len(sys.argv) == 4
                else datetime.date.today())
    rows = load_rows(csv_path)
    report = render_report(rows, run_date)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(report)
    print(f"Wrote report to {out_path}")


if __name__ == "__main__":
    main()
