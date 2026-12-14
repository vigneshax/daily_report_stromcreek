#!/usr/bin/env python3
"""
Generates the Storm Creek daily OCR accuracy/error report from a CSV export
of the "Live Orders" sheet in the tracker spreadsheet:
https://docs.google.com/spreadsheets/d/1SGFQmGZ59tKD4tdWKG3o1acZsZtZM85kN3sbUKUSGH4

Usage:
    python3 generate_report.py <live_orders.csv> <output_report.md>

The CSV must have the header:
Sr No,Date,Week#,Allotment,Processed By,Message ID,Order Status,PO Number,
Line,Product ID,Distributor,AX Comments,Issue related,TID
"""
import csv
import re
import sys
import datetime
from collections import Counter, defaultdict

ISSUE_CATEGORIES = ("OCR Issue", "PO Issue", "Storm Creek Issue", "OCR / Email Format")
OCR_CATEGORIES = ("OCR Issue", "OCR / Email Format")  # errors the app itself owns

THEME_BUCKETS = {
    "STC (State To Credit)": r"\bSTC\b|state to credit",
    "Reporting Group / AIM / Facilis": r"reporting group|\bRG:?\b|\bAIM\b|facilis",
    "Ship To / Address": r"ship ?to|shipping address|secondline|second line",
    "Account Number / Shipping Acct ID": r"account number|acct|account id",
    "PO Number": r"po number|po#|po #",
    "PO Contact Email/Mail": r"po contact|po mail|contact email",
    "Quantity/Qty": r"\bqty\b|quantity",
    "Color/Size": r"\bcolor\b|\bsize\b",
    "Ship Method": r"ship method|shipping method|carrier",
    "Company Name": r"company name",
    "Product ID / Part ID / SKU": r"product id|part id|\bsku\b",
    "PO Total": r"po total",
    "Order Type": r"order type",
    "Account not set up (SC master data)": r"not (been )?set ?up|not listed in customer",
}


def parse_date(s):
    m, d, y = s.strip().split("/")
    return datetime.date(int(y), int(m), int(d))


def load_rows(csv_path):
    rows = [r for r in csv.DictReader(open(csv_path, newline="", encoding="utf-8"))]
    rows = [r for r in rows if r["Date"].strip()]
    for r in rows:
        r["_date"] = parse_date(r["Date"])
        r["Issue related"] = r.get("Issue related", "").strip()
        r["Distributor"] = r.get("Distributor", "").strip()
    return rows


def norm(s):
    return " ".join(s.strip().split()).title()


def summarize(recs):
    total = len(recs)
    acc = sum(1 for r in recs if r["Issue related"] == "Accurate Orders")
    ocr = sum(1 for r in recs if r["Issue related"] in OCR_CATEGORIES)
    return dict(total=total, accurate=acc, ocr=ocr,
                acc_pct=acc / total * 100 if total else 0,
                ocr_acc_pct=(1 - ocr / total) * 100 if total else 0)


def render_latest_day(rows, trend):
    days = [d["date"] for d in trend]
    latest = days[-1]
    day_rows = [r for r in rows if r["_date"] == latest]
    prev7 = set(days[-8:-1])
    prev_rows = [r for r in rows if r["_date"] in prev7]
    last7 = set(days[-7:])
    prior7 = set(days[-14:-7])
    l7 = summarize([r for r in rows if r["_date"] in last7])
    p7 = summarize([r for r in rows if r["_date"] in prior7])
    sd, sp = summarize(day_rows), summarize(prev_rows)
    L = [f"## Latest day: {latest}", ""]
    L.append("| Window | Orders | Overall accuracy | OCR (app) accuracy |")
    L.append("|---|---|---|---|")
    for name, s in ((str(latest), sd), ("Prior 7 logged days (avg)", sp),
                    ("Last 7 logged days", l7), ("Previous 7 logged days", p7)):
        L.append(f"| {name} | {s['total']} | {s['acc_pct']:.1f}% | {s['ocr_acc_pct']:.1f}% |")
    L.append("")
    L.append("_OCR (app) accuracy counts only `OCR Issue` / `OCR / Email Format` as errors; "
             "PO Issue (bad customer PO) and Storm Creek Issue (SC master data) are excluded "
             "because the app cannot fix them._")
    L.append("")
    flagged = [r for r in day_rows if r["Issue related"] != "Accurate Orders"]
    L.append(f"### Flagged orders on {latest} ({len(flagged)})")
    L.append("")
    L.append("| Category | Distributor | Processed By | Reviewer comment |")
    L.append("|---|---|---|---|")
    order = {c: i for i, c in enumerate(OCR_CATEGORIES + ("PO Issue", "Storm Creek Issue"))}
    for r in sorted(flagged, key=lambda r: order.get(r["Issue related"], 99)):
        cat = r["Issue related"] or "(uncategorized)"
        com = " ".join(r["AX Comments"].split()).replace("|", "/") or "—"
        L.append(f"| {cat} | {r['Distributor'] or '—'} | {r['Processed By']} | {com} |")
    L.append("")
    return L, l7, p7


def distributor_movers(rows, trend, min_orders=10):
    days = [d["date"] for d in trend]
    last7, prior7 = set(days[-7:]), set(days[-14:-7])
    a, b = defaultdict(list), defaultdict(list)
    for r in rows:
        if not r["Distributor"]:
            continue
        if r["_date"] in last7:
            a[r["Distributor"]].append(r)
        elif r["_date"] in prior7:
            b[r["Distributor"]].append(r)
    out = []
    for dist in a:
        if len(a[dist]) >= min_orders and len(b.get(dist, [])) >= min_orders:
            x, y = summarize(a[dist]), summarize(b[dist])
            out.append(dict(distributor=dist, now=x, before=y,
                            delta=x["acc_pct"] - y["acc_pct"]))
    out.sort(key=lambda d: d["delta"])
    return out


def ocr_subcategories(rows, since):
    c = Counter()
    for r in rows:
        if r["_date"] >= since and r["Issue related"] in OCR_CATEGORIES:
            sub = norm(r.get("Secondary Cat for OCR Issue", ""))
            if sub and sub.lower() != "accurate orders":
                c[sub] += 1
    return c


def theme_breakdown(issue_rows):
    counts = Counter()
    for r in issue_rows:
        c = r["AX Comments"]
        for name, pat in THEME_BUCKETS.items():
            if re.search(pat, c, re.IGNORECASE):
                counts[name] += 1
    return counts


def daily_trend(rows):
    by_date = defaultdict(list)
    for r in rows:
        by_date[r["_date"]].append(r)
    out = []
    for d in sorted(by_date):
        recs = by_date[d]
        total = len(recs)
        acc = sum(1 for r in recs if r["Issue related"] == "Accurate Orders")
        ocr = sum(1 for r in recs if r["Issue related"] in OCR_CATEGORIES)
        po = sum(1 for r in recs if r["Issue related"] == "PO Issue")
        sc = sum(1 for r in recs if r["Issue related"] == "Storm Creek Issue")
        out.append(
            dict(date=d, total=total, accurate=acc, ocr=ocr, po=po, sc=sc,
                 accuracy_pct=(acc / total * 100 if total else 0))
        )
    return out


def distributor_breakdown(rows, min_orders=15):
    by_dist = defaultdict(list)
    for r in rows:
        if r["Distributor"].strip():
            by_dist[r["Distributor"]].append(r)
    out = []
    for dist, recs in by_dist.items():
        if len(recs) < min_orders:
            continue
        total = len(recs)
        acc = sum(1 for r in recs if r["Issue related"] == "Accurate Orders")
        out.append(dict(distributor=dist, total=total, accurate=acc,
                         accuracy_pct=acc / total * 100))
    out.sort(key=lambda x: x["accuracy_pct"])
    return out


def associate_breakdown(rows):
    by_assoc = defaultdict(list)
    for r in rows:
        if r["Processed By"].strip():
            by_assoc[r["Processed By"]].append(r)
    out = []
    for assoc, recs in by_assoc.items():
        total = len(recs)
        acc = sum(1 for r in recs if r["Issue related"] == "Accurate Orders")
        out.append(dict(associate=assoc, total=total, accurate=acc,
                         accuracy_pct=acc / total * 100))
    out.sort(key=lambda x: -x["total"])
    return out


def render_report(rows, report_date):
    trend = daily_trend(rows)
    issue_rows = [r for r in rows if r["Issue related"] in ISSUE_CATEGORIES]
    themes = theme_breakdown(issue_rows)
    dists = distributor_breakdown(rows)
    assocs = associate_breakdown(rows)

    total = len(rows)
    acc_total = sum(1 for r in rows if r["Issue related"] == "Accurate Orders")
    overall_pct = acc_total / total * 100 if total else 0

    recent = trend[-3:] if len(trend) >= 3 else trend
    recent_total = sum(d["total"] for d in recent)
    recent_acc = sum(d["accurate"] for d in recent)
    recent_pct = recent_acc / recent_total * 100 if recent_total else 0

    first = trend[:3] if len(trend) >= 3 else trend
    first_total = sum(d["total"] for d in first)
    first_acc = sum(d["accurate"] for d in first)
    first_pct = first_acc / first_total * 100 if first_total else 0

    lines = []
    lines.append(f"# Storm Creek OCR Daily Report — {report_date}")
    lines.append("")
    lines.append(f"Data source: Live Orders sheet, {total} orders logged, "
                 f"{trend[0]['date']} to {trend[-1]['date']}.")
    lines.append("")
    lines.append("## Headline")
    lines.append(f"- Overall accuracy (all logged orders): **{overall_pct:.1f}%** "
                 f"({acc_total}/{total})")
    lines.append(f"- Last 3 logged days: **{recent_pct:.1f}%** ({recent_acc}/{recent_total})")
    lines.append(f"- First 3 logged days: **{first_pct:.1f}%** ({first_acc}/{first_total})")
    trend_word = "improved" if recent_pct > first_pct else "declined"
    lines.append(f"- Trend: accuracy has **{trend_word}** by "
                 f"{abs(recent_pct - first_pct):.1f} points since the start of this window.")
    lines.append("")

    ld, l7, p7 = render_latest_day(rows, trend)
    lines.extend(ld)

    days = [d["date"] for d in trend]
    since7 = days[-7] if len(days) >= 7 else days[0]
    prior_start = days[-14] if len(days) >= 14 else days[0]
    rec_issues = [r for r in issue_rows if r["_date"] >= since7]
    pri_issues = [r for r in issue_rows if prior_start <= r["_date"] < since7]
    t_now, t_prev = theme_breakdown(rec_issues), theme_breakdown(pri_issues)
    lines.append("## Error themes — last 7 logged days vs previous 7")
    lines.append("")
    lines.append(f"Flagged orders: {len(rec_issues)} (last 7) vs {len(pri_issues)} (previous 7).")
    lines.append("")
    lines.append("| Theme | Last 7 | Previous 7 | Change |")
    lines.append("|---|---|---|---|")
    for name in sorted(set(t_now) | set(t_prev), key=lambda n: -t_now.get(n, 0)):
        n, p = t_now.get(name, 0), t_prev.get(name, 0)
        lines.append(f"| {name} | {n} | {p} | {n - p:+d} |")
    lines.append("")
    subs = ocr_subcategories(rows, since7)
    if subs:
        lines.append("Reviewer secondary category for OCR issues (last 7 days): " +
                     ", ".join(f"{k} ({v})" for k, v in subs.most_common(10)) + ".")
        lines.append("")

    movers = distributor_movers(rows, trend)
    lines.append("## Account trend — biggest week-over-week moves")
    lines.append("")
    lines.append("(Distributors with 10+ orders in both 7-day windows)")
    lines.append("")
    lines.append("| Distributor | Prev 7 acc. | Last 7 acc. | Change | Last 7 OCR errors |")
    lines.append("|---|---|---|---|---|")
    for m in movers[:5] + [m for m in movers[-3:] if m not in movers[:5]]:
        lines.append(f"| {m['distributor']} | {m['before']['acc_pct']:.1f}% ({m['before']['total']}) | "
                     f"{m['now']['acc_pct']:.1f}% ({m['now']['total']}) | {m['delta']:+.1f} pts | "
                     f"{m['now']['ocr']} |")
    lines.append("")

    lines.append("## Daily trend (all logged days)")
    lines.append("")
    lines.append("| Date | Orders | Accurate | Accuracy % | OCR Issue (+Email Fmt) | PO Issue | Storm Creek Issue |")
    lines.append("|---|---|---|---|---|---|---|")
    for d in trend:
        lines.append(f"| {d['date']} | {d['total']} | {d['accurate']} | "
                     f"{d['accuracy_pct']:.1f}% | {d['ocr']} | {d['po']} | {d['sc']} |")
    lines.append("")

    lines.append("## Error categorization — full history (recurring themes in flagged orders)")
    lines.append("")
    lines.append(f"Out of {len(issue_rows)} flagged orders, comment themes break down as "
                 "(a single order can carry more than one theme):")
    lines.append("")
    lines.append("| Theme | Count | % of flagged orders |")
    lines.append("|---|---|---|")
    for name, count in themes.most_common():
        lines.append(f"| {name} | {count} | {count/len(issue_rows)*100:.1f}% |")
    lines.append("")

    lines.append("## Accounts/distributors needing the most attention")
    lines.append("")
    lines.append("(Accounts with 15+ orders in the logged window, sorted worst first)")
    lines.append("")
    lines.append("| Distributor | Orders | Accuracy % |")
    lines.append("|---|---|---|")
    for d in dists[:10]:
        lines.append(f"| {d['distributor']} | {d['total']} | {d['accuracy_pct']:.1f}% |")
    lines.append("")

    lines.append("## Associate accuracy (orders processed)")
    lines.append("")
    lines.append("| Processed By | Orders | Accuracy % |")
    lines.append("|---|---|---|")
    for a in assocs:
        lines.append(f"| {a['associate']} | {a['total']} | {a['accuracy_pct']:.1f}% |")
    lines.append("")

    return "\n".join(lines)


def main():
    if len(sys.argv) not in (3, 4):
        print(__doc__)
        sys.exit(1)
    csv_path, out_path = sys.argv[1], sys.argv[2]
    rows = load_rows(csv_path)
    report_date = sys.argv[3] if len(sys.argv) > 3 else datetime.date.today().isoformat()
    report = render_report(rows, report_date)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(report)
    print(f"Wrote report to {out_path}")


if __name__ == "__main__":
    main()
