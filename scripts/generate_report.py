#!/usr/bin/env python3
"""
Generates the Storm Creek daily OCR accuracy/error report from a CSV export
of the "Live Orders" sheet in the tracker spreadsheet:
https://docs.google.com/spreadsheets/d/1SGFQmGZ59tKD4tdWKG3o1acZsZtZM85kN3sbUKUSGH4

Usage:
    python3 generate_report.py <live_orders.csv> <output_report.md> [YYYY-MM-DD]

The optional date is the report run date (defaults to today). The report
focuses on the most recent logged day, compared against the trailing 7 and
30 logged days.

Required columns (extra columns are ignored):
Date, Processed By, Order Status, Distributor, AX Comments, Issue related
Optional: Secondary Cat for OCR Issue
"""
import csv
import re
import sys
import datetime
from collections import Counter, defaultdict

ACCURATE = "Accurate Orders"
# "OCR / Email Format" is treated as an OCR-side failure.
ISSUE_CATEGORIES = ("OCR Issue", "OCR / Email Format", "PO Issue", "Storm Creek Issue")
OCR_SIDE = ("OCR Issue", "OCR / Email Format")
REVIEWED = (ACCURATE,) + ISSUE_CATEGORIES

THEME_BUCKETS = {
    "Part ID / Line not captured or wrong": r"part ?id|product id|\bsku\b|item (?:number|#)|line \d+.*not captured|product code",
    "Ship To / Address": r"ship ?to|shipping address|ship address|dropship|secondline|second line|distributor'?s address",
    "Account Number": r"account number|incorrect account|\bacct\b|account id|account was",
    "Color": r"\bcolou?r\b|\bnavy\b|\bwhite\b|\bblack\b|\bgr[ae]y\b",
    "Size": r"\bsize\b",
    "STC (Ship To Credit)": r"\bSTC\b|state to credit|ship to credit",
    "Reporting Group / AIM / Facilis": r"reporting group|\bRG\b|\bAIM\b|facilis",
    "Ship Method / Carrier": r"ship(?:ping)? method|carrier|\bups\b|fedex",
    "Unnecessary text captured (Ref/notes)": r"unnecessary|\bref\b|ref:",
    "Name in both Ship To and Company": r"both ship to and company|company name",
    "PO Number": r"po number|po#|po #|wrong po",
    "PO Contact / Email": r"po contact|po mail|contact email|email",
    "Quantity": r"\bqty\b|quantity",
    "Order Type": r"order type",
    "PO Total / Pricing": r"po total|pric",
    "In-hands / FF / Dates": r"in.?hands|\bFF\b|ship date|due date",
}


def parse_date(s):
    try:
        m, d, y = s.strip().split("/")
        return datetime.date(int(y), int(m), int(d))
    except ValueError:
        return None


def load_rows(csv_path):
    rows = []
    for r in csv.DictReader(open(csv_path, newline="", encoding="utf-8")):
        d = parse_date(r.get("Date", ""))
        if not d:
            continue
        r["_date"] = d
        r["_issue"] = (r.get("Issue related") or "").strip()
        r["_dist"] = (r.get("Distributor") or "").strip()
        r["_sec"] = (r.get("Secondary Cat for OCR Issue") or "").strip()
        rows.append(r)
    return rows


def reviewed(rows):
    return [r for r in rows if r["_issue"] in REVIEWED]


def acc_stats(rows):
    rv = reviewed(rows)
    n = len(rv)
    a = sum(1 for r in rv if r["_issue"] == ACCURATE)
    ocr = sum(1 for r in rv if r["_issue"] in OCR_SIDE)
    return dict(n=n, acc=a, pct=(a / n * 100 if n else 0.0),
                ocr=ocr, ocr_pct=(ocr / n * 100 if n else 0.0),
                po=sum(1 for r in rv if r["_issue"] == "PO Issue"),
                sc=sum(1 for r in rv if r["_issue"] == "Storm Creek Issue"))


def themes(rows):
    c = Counter()
    for r in rows:
        txt = r.get("AX Comments") or ""
        hit = False
        for name, pat in THEME_BUCKETS.items():
            if re.search(pat, txt, re.IGNORECASE):
                c[name] += 1
                hit = True
        if not hit:
            c["Other / uncategorized"] += 1
    return c


def norm_sec(s):
    s = re.sub(r"\s*/\s*", "/", s.strip()).lower()
    return s.title() if s else ""


def fmt_pct(x):
    return f"{x:.1f}%"


def arrow(delta, threshold=0.5):
    if abs(delta) < threshold:
        return "→"
    up = delta > 0
    return "▲" if up else "▼"


def render(rows, run_date):
    days = sorted({r["_date"] for r in rows})
    by_day = defaultdict(list)
    for r in rows:
        by_day[r["_date"]].append(r)
    latest = days[-1]
    prev7 = days[-8:-1]
    last30 = days[-30:]
    prior30 = days[-60:-30]
    last14 = days[-14:]
    prior14 = days[-28:-14]

    def rows_for(ds):
        s = set(ds)
        return [r for r in rows if r["_date"] in s]

    t = acc_stats(by_day[latest])
    p7 = acc_stats(rows_for(prev7))
    l30 = acc_stats(rows_for(last30))
    p30 = acc_stats(rows_for(prior30))
    allst = acc_stats(rows)
    unreviewed_today = len(by_day[latest]) - t["n"]

    L = []
    w = L.append
    w(f"# Storm Creek OCR Daily Report — {run_date}")
    w("")
    w(f"Source: *Live Orders* tab, {len(rows)} logged orders, {days[0]} → {latest} "
      f"({len(days)} working days). **Report day = {latest}** (latest logged day).")
    w("")
    w("Accuracy = Accurate Orders ÷ reviewed orders (rows with a blank *Issue related* — "
      "mostly File Rejected — are excluded). \"OCR side\" = OCR Issue + OCR / Email Format.")
    w("")

    # ---------- Headline
    w("## Headline")
    w("")
    w("| Window | Reviewed | Accuracy | OCR-side errors | PO issues | Storm Creek issues |")
    w("|---|---|---|---|---|---|")
    for label, s in ((f"**{latest}**", t), ("Prev 7 days", p7), ("Last 30 days", l30),
                     ("Prior 30 days", p30), ("All time", allst)):
        w(f"| {label} | {s['n']} | {fmt_pct(s['pct'])} | {s['ocr']} ({fmt_pct(s['ocr_pct'])}) "
          f"| {s['po']} | {s['sc']} |")
    w("")
    d7 = t["pct"] - p7["pct"]
    d30 = l30["pct"] - p30["pct"]
    w(f"- {latest} accuracy **{fmt_pct(t['pct'])}** — {arrow(d7)} {d7:+.1f} pts vs prev-7-day avg "
      f"({fmt_pct(p7['pct'])}). OCR-side error rate {fmt_pct(t['ocr_pct'])} vs "
      f"{fmt_pct(p7['ocr_pct'])}.")
    w(f"- 30-day trend: {arrow(d30)} {d30:+.1f} pts ({fmt_pct(p30['pct'])} → {fmt_pct(l30['pct'])}).")
    if unreviewed_today:
        w(f"- {unreviewed_today} order(s) on {latest} have no review outcome yet (excluded).")
    w("")

    # ---------- Today's errors
    today_issues = [r for r in by_day[latest] if r["_issue"] in ISSUE_CATEGORIES]
    w(f"## Errors on {latest} ({len(today_issues)} flagged)")
    w("")
    tt = themes(today_issues)
    w("| Theme | Orders |")
    w("|---|---|")
    for name, c in tt.most_common():
        w(f"| {name} | {c} |")
    w("")
    w("<details><summary>All flagged orders</summary>")
    w("")
    w("| Distributor | Category | Reviewer comment |")
    w("|---|---|---|")
    for r in sorted(today_issues, key=lambda r: (r["_issue"], r["_dist"])):
        cm = re.sub(r"\s+", " ", (r.get("AX Comments") or "")).replace("|", "/").strip()
        w(f"| {r['_dist']} | {r['_issue']} | {cm[:220]} |")
    w("")
    w("</details>")
    w("")

    # ---------- Theme trend
    rec = [r for r in rows_for(last14) if r["_issue"] in ISSUE_CATEGORIES]
    old = [r for r in rows_for(prior14) if r["_issue"] in ISSUE_CATEGORIES]
    n_rec = len(reviewed(rows_for(last14))) or 1
    n_old = len(reviewed(rows_for(prior14))) or 1
    tr, to = themes(rec), themes(old)
    w("## Error themes — last 14 days vs prior 14 days")
    w("")
    w("Rate = flagged orders mentioning the theme per 100 reviewed orders (an order can hit "
      "several themes).")
    w("")
    w("| Theme | Last 14d | Rate | Prior 14d | Rate | Trend |")
    w("|---|---|---|---|---|---|")
    for name in sorted(set(tr) | set(to), key=lambda k: -tr.get(k, 0)):
        a, b = tr.get(name, 0), to.get(name, 0)
        ra, rb = a / n_rec * 100, b / n_old * 100
        w(f"| {name} | {a} | {ra:.2f} | {b} | {rb:.2f} | {arrow(ra - rb, 0.2)} {ra - rb:+.2f} |")
    w("")
    sec = Counter(norm_sec(r["_sec"]) for r in rows_for(last30)
                  if r["_issue"] in ISSUE_CATEGORIES and r["_sec"] and r["_sec"] != ACCURATE)
    if sec:
        w("Reviewer-assigned secondary categories (last 30 days, where filled in): " +
          ", ".join(f"{k} ({v})" for k, v in sec.most_common(10)) + ".")
        w("")

    # ---------- Category mix by week
    w("## Weekly trend")
    w("")
    w("| Week starting | Reviewed | Accuracy | OCR Issue | OCR/Email Fmt | PO Issue | SC Issue |")
    w("|---|---|---|---|---|---|---|")
    by_week = defaultdict(list)
    for r in rows:
        wk = r["_date"] - datetime.timedelta(days=r["_date"].weekday())
        by_week[wk].append(r)
    for wk in sorted(by_week)[-10:]:
        rv = reviewed(by_week[wk])
        c = Counter(r["_issue"] for r in rv)
        n = len(rv)
        w(f"| {wk} | {n} | {fmt_pct(c[ACCURATE] / n * 100 if n else 0)} | {c['OCR Issue']} | "
          f"{c['OCR / Email Format']} | {c['PO Issue']} | {c['Storm Creek Issue']} |")
    w("")

    w("### Daily (last 10 logged days)")
    w("")
    w("| Date | Reviewed | Accuracy | OCR-side | PO | SC |")
    w("|---|---|---|---|---|---|")
    for d in days[-10:]:
        s = acc_stats(by_day[d])
        w(f"| {d} | {s['n']} | {fmt_pct(s['pct'])} | {s['ocr']} | {s['po']} | {s['sc']} |")
    w("")

    # ---------- Accounts
    def dist_stats(rs):
        g = defaultdict(list)
        for r in reviewed(rs):
            if r["_dist"]:
                g[r["_dist"]].append(r)
        return g

    g14, g_old = dist_stats(rows_for(last14)), dist_stats(rows_for(prior14))
    w("## Accounts (distributors) — last 14 days")
    w("")
    w("### Most OCR-side errors")
    w("")
    w("| Distributor | Orders | OCR-side errors | Accuracy | Prior 14d accuracy | Top themes |")
    w("|---|---|---|---|---|---|")
    ranked = sorted(g14.items(), key=lambda kv: -sum(1 for r in kv[1] if r["_issue"] in OCR_SIDE))
    for dist, rs in ranked[:12]:
        e = sum(1 for r in rs if r["_issue"] in OCR_SIDE)
        if e == 0:
            break
        s = acc_stats(rs)
        po = acc_stats(g_old.get(dist, []))
        prior = fmt_pct(po["pct"]) if po["n"] else "—"
        top = ", ".join(k for k, _ in themes([r for r in rs if r["_issue"] in OCR_SIDE]).most_common(3))
        w(f"| {dist} | {s['n']} | {e} | {fmt_pct(s['pct'])} | {prior} | {top} |")
    w("")
    w("### Biggest accuracy drops (≥10 orders in both windows)")
    w("")
    moves = []
    for dist, rs in g14.items():
        if len(rs) >= 10 and len(g_old.get(dist, [])) >= 10:
            a, b = acc_stats(rs)["pct"], acc_stats(g_old[dist])["pct"]
            moves.append((a - b, dist, len(rs), a, b))
    moves.sort()
    drops = [m for m in moves if m[0] <= -5][:8]
    gains = [m for m in sorted(moves, reverse=True) if m[0] >= 5][:5]
    if drops:
        w("| Distributor | Orders (14d) | Prior 14d | Last 14d | Change |")
        w("|---|---|---|---|---|")
        for dlt, dist, n, a, b in drops:
            w(f"| {dist} | {n} | {fmt_pct(b)} | {fmt_pct(a)} | ▼ {dlt:+.1f} |")
    else:
        w("No account dropped by 5+ points.")
    w("")
    if gains:
        w("Improved: " + "; ".join(f"{dist} {fmt_pct(b)} → {fmt_pct(a)}"
                                   for _, dist, _, a, b in gains) + ".")
        w("")

    # chronic low-accuracy accounts, 30 days
    g30 = dist_stats(rows_for(last30))
    chronic = sorted(((acc_stats(rs), d) for d, rs in g30.items() if len(rs) >= 20),
                     key=lambda x: x[0]["pct"])[:8]
    w("### Lowest accuracy, last 30 days (≥20 orders)")
    w("")
    w("| Distributor | Orders | Accuracy | OCR-side | PO |")
    w("|---|---|---|---|---|")
    for s, d in chronic:
        w(f"| {d} | {s['n']} | {fmt_pct(s['pct'])} | {s['ocr']} | {s['po']} |")
    w("")

    # ---------- Associates
    w("## Reviewers (last 7 logged days)")
    w("")
    w("| Processed By | Reviewed | Accuracy | OCR-side flagged |")
    w("|---|---|---|---|")
    ga = defaultdict(list)
    for r in reviewed(rows_for(days[-7:])):
        if (r.get("Processed By") or "").strip():
            ga[r["Processed By"].strip()].append(r)
    for a, rs in sorted(ga.items(), key=lambda kv: -len(kv[1])):
        s = acc_stats(rs)
        w(f"| {a} | {s['n']} | {fmt_pct(s['pct'])} | {s['ocr']} |")
    w("")

    # ---------- Where to improve
    w("## Where improvement is needed (auto-ranked)")
    w("")
    ocr14 = [r for r in rows_for(last14) if r["_issue"] in OCR_SIDE]
    top_ocr = themes(ocr14).most_common(5)
    for i, (name, c) in enumerate(top_ocr, 1):
        dists = Counter(r["_dist"] for r in ocr14
                        if re.search(THEME_BUCKETS.get(name, r"$^"), r.get("AX Comments") or "", re.I))
        who = ", ".join(f"{d} ({n})" for d, n in dists.most_common(3)) if dists else "spread out"
        w(f"{i}. **{name}** — {c} OCR-side orders in 14 days "
          f"({c / n_rec * 100:.2f} per 100). Concentrated in: {who}.")
    w("")
    return "\n".join(L)


def main():
    if len(sys.argv) not in (3, 4):
        print(__doc__)
        sys.exit(1)
    rows = load_rows(sys.argv[1])
    run_date = sys.argv[3] if len(sys.argv) == 4 else datetime.date.today().isoformat()
    with open(sys.argv[2], "w", encoding="utf-8") as f:
        f.write(render(rows, run_date))
    print(f"Wrote report to {sys.argv[2]}")


if __name__ == "__main__":
    main()
