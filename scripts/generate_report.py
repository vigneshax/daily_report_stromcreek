#!/usr/bin/env python3
"""
Generates the Storm Creek daily OCR accuracy/error report from a CSV export
of the "Live Orders" sheet in the tracker spreadsheet:
https://docs.google.com/spreadsheets/d/1SGFQmGZ59tKD4tdWKG3o1acZsZtZM85kN3sbUKUSGH4

Usage:
    python3 generate_report.py <live_orders.csv> <output_report.md> [YYYY-MM-DD]

The optional date is the report's run date (defaults to today). The report
focuses on the most recent logged day that has reviewed orders, and compares
it to the trailing days/weeks.

Required columns: Date, Processed By, Message ID, Order Status, Distributor,
AX Comments, Issue related. Optional: Secondary Cat for OCR Issue,
"Distributor wise ", Dev Notes, Status.

Definitions
- Reviewed order: a row with a Distributor or Message ID and a non-blank
  "Issue related". Pre-filled placeholder rows (date only) are ignored.
- Strict accuracy: Accurate Orders / reviewed orders.
- OCR accuracy: 1 - (OCR Issue + OCR / Email Format) / reviewed orders.
  This is the number the OCR/logic team owns; PO Issue (bad/ambiguous PO from
  the distributor) and Storm Creek Issue are not OCR faults.
"""
import csv
import re
import sys
import datetime
from collections import Counter, defaultdict

ACCURATE = "accurate orders"
OCR_CATS = {"ocr issue", "ocr / email format"}

# Ordered: first match wins for the "primary theme" of a comment, but every
# matching theme is counted in the theme table.
THEME_BUCKETS = [
    ("Account number / shipper #", r"account|acct|shipper (?:number|no|#|id)|shipping id"),
    ("Ship method / carrier", r"ship(?:ping)? ?method|carrier|\bFF\b|ground|fedex|ups\b|3rd party|third party"),
    ("Order type (PSST etc.)", r"order type|psst"),
    ("STC", r"\bSTC\b|state to credit|ship(?:ping)? to credit"),
    ("Reporting group / AIM / Facilis", r"reporting group|\bRG\b|\bAIM\b|facilis"),
    ("Ship-to address", r"ship ?to|shipping address|address|second ?line|zip|attention|attn"),
    ("PO number", r"po ?number|po ?#|po no"),
    ("PO contact / email", r"po contact|po mail|contact|email"),
    ("Product / part ID / line", r"product ?(?:id|code)|part ?(?:id|number|#|no)|\bsku\b|style|line ?item|line/part|item ?(?:number|#|id|code|no)|(?:wrong|incorrect) item"),
    ("Color", r"colou?r|\bblack\b|\bnavy\b|\bblue\b|\bgr[ae]y\b|\bwhite\b|\bred\b"),
    ("Size", r"\bsizes?\b|\b(?:xs|xl|xxl|[2-6]xl)\b"),
    ("Quantity", r"\bqty\b|quantity"),
    ("Company name", r"company name|company"),
    ("In-hands / ship date", r"in ?hands|ship date|due date|\bdate\b"),
    ("Decoration / hangtag / notes", r"decor|logo|embroider|hang ?tag|imprint|note"),
]


def norm(s):
    return (s or "").strip()


def parse_date(s):
    m, d, y = s.strip().split("/")
    return datetime.date(int(y), int(m), int(d))


def load_rows(csv_path):
    rows = []
    for r in csv.DictReader(open(csv_path, newline="", encoding="utf-8")):
        r = {k.strip(): v for k, v in r.items() if k}
        if not norm(r.get("Date")):
            continue
        if not (norm(r.get("Distributor")) or norm(r.get("Message ID"))):
            continue  # pre-filled placeholder row
        try:
            r["_date"] = parse_date(r["Date"])
        except ValueError:
            continue
        cat = norm(r.get("Issue related")).lower()
        r["_cat"] = cat
        r["_reviewed"] = bool(cat)
        r["_accurate"] = cat == ACCURATE
        r["_ocr"] = cat in OCR_CATS
        r["_po"] = cat == "po issue"
        r["_sc"] = cat == "storm creek issue"
        r["_dist"] = re.sub(r"\s+", " ", norm(r.get("Distributor"))) or "(blank)"
        r["_themes"] = themes_for(r.get("AX Comments", ""))
        rows.append(r)
    return rows


def themes_for(comment):
    c = comment or ""
    return [name for name, pat in THEME_BUCKETS if re.search(pat, c, re.IGNORECASE)] or (
        ["Other / uncategorized"] if c.strip() else [])


def stats(recs):
    rev = [r for r in recs if r["_reviewed"]]
    n = len(rev)
    acc = sum(r["_accurate"] for r in rev)
    ocr = sum(r["_ocr"] for r in rev)
    po = sum(r["_po"] for r in rev)
    sc = sum(r["_sc"] for r in rev)
    return dict(
        n=n, acc=acc, ocr=ocr, po=po, sc=sc,
        unreviewed=len(recs) - n,
        rejected=sum("reject" in norm(r.get("Order Status")).lower() for r in recs),
        strict=(acc / n * 100) if n else None,
        ocr_acc=((n - ocr) / n * 100) if n else None,
    )


def pct(v):
    return "n/a" if v is None else f"{v:.1f}%"


def delta(a, b):
    if a is None or b is None:
        return "n/a"
    d = a - b
    arrow = "▲" if d > 0.05 else ("▼" if d < -0.05 else "■")
    return f"{arrow} {d:+.1f} pts"


def render_report(rows, run_date):
    by_date = defaultdict(list)
    for r in rows:
        by_date[r["_date"]].append(r)
    reviewed_dates = sorted(d for d, recs in by_date.items() if any(r["_reviewed"] for r in recs))
    if not reviewed_dates:
        return f"# Storm Creek OCR Daily Report — {run_date}\n\nNo reviewed orders found.\n"

    day = reviewed_dates[-1]
    prev_day = reviewed_dates[-2] if len(reviewed_dates) > 1 else None
    last5 = reviewed_dates[-5:]
    prior5 = reviewed_dates[-10:-5]
    last10 = set(reviewed_dates[-10:])
    prior20 = set(reviewed_dates[-30:-10])

    def sel(dates):
        ds = set(dates)
        return [r for r in rows if r["_date"] in ds]

    s_day = stats(by_date[day])
    s_prev = stats(by_date[prev_day]) if prev_day else stats([])
    s_l5, s_p5 = stats(sel(last5)), stats(sel(prior5))
    s_all = stats(rows)
    month_dates = [d for d in reviewed_dates if (d.year, d.month) == (day.year, day.month)]
    s_month = stats(sel(month_dates))

    L = []
    L.append(f"# Storm Creek OCR Daily Report — {run_date}")
    L.append("")
    L.append(f"Source: *Live Orders* tab, {s_all['n']:,} reviewed orders logged "
             f"{reviewed_dates[0]:%b %d} – {day:%b %d, %Y} ({len(reviewed_dates)} working days).  ")
    L.append(f"Focus day: **{day:%a %b %d, %Y}** (latest day with reviewed orders).")
    if run_date != day.isoformat():
        gap = (datetime.date.fromisoformat(run_date) - day).days
        L.append(f"> Note: the sheet has no reviewed orders after {day:%b %d}; "
                 f"run date is {gap} day(s) later.")
    if s_day["unreviewed"]:
        L.append(f"> {s_day['unreviewed']} order(s) on {day:%b %d} have no \"Issue related\" value yet "
                 "and are excluded from accuracy.")
    L.append("")

    # ---- Headline
    L.append("## Headline")
    L.append("")
    L.append("| Metric | Focus day | Prev. day | Last 5 days | Prior 5 days | Month-to-date | All time |")
    L.append("|---|---|---|---|---|---|---|")
    L.append(f"| Orders reviewed | {s_day['n']} | {s_prev['n']} | {s_l5['n']} | {s_p5['n']} | {s_month['n']} | {s_all['n']} |")
    L.append(f"| **OCR accuracy** | **{pct(s_day['ocr_acc'])}** | {pct(s_prev['ocr_acc'])} | {pct(s_l5['ocr_acc'])} | {pct(s_p5['ocr_acc'])} | {pct(s_month['ocr_acc'])} | {pct(s_all['ocr_acc'])} |")
    L.append(f"| Strict accuracy (no flag at all) | {pct(s_day['strict'])} | {pct(s_prev['strict'])} | {pct(s_l5['strict'])} | {pct(s_p5['strict'])} | {pct(s_month['strict'])} | {pct(s_all['strict'])} |")
    L.append(f"| OCR issues | {s_day['ocr']} | {s_prev['ocr']} | {s_l5['ocr']} | {s_p5['ocr']} | {s_month['ocr']} | {s_all['ocr']} |")
    L.append(f"| PO issues (distributor side) | {s_day['po']} | {s_prev['po']} | {s_l5['po']} | {s_p5['po']} | {s_month['po']} | {s_all['po']} |")
    L.append(f"| Storm Creek issues | {s_day['sc']} | {s_prev['sc']} | {s_l5['sc']} | {s_p5['sc']} | {s_month['sc']} | {s_all['sc']} |")
    L.append(f"| Files rejected | {s_day['rejected']} | {s_prev['rejected']} | {s_l5['rejected']} | {s_p5['rejected']} | {s_month['rejected']} | {s_all['rejected']} |")
    L.append("")
    L.append(f"- OCR accuracy vs previous day: **{delta(s_day['ocr_acc'], s_prev['ocr_acc'])}**; "
             f"last 5 days vs prior 5: **{delta(s_l5['ocr_acc'], s_p5['ocr_acc'])}**.")
    L.append("- *OCR accuracy* counts only `OCR Issue` / `OCR / Email Format` as misses. "
             "*Strict accuracy* also counts PO and Storm Creek issues.")
    L.append("")

    # ---- Weekly trend
    L.append("## Weekly trend")
    L.append("")
    L.append("| Week of | Orders | OCR accuracy | Strict accuracy | OCR issues | PO issues |")
    L.append("|---|---|---|---|---|---|")
    weeks = defaultdict(list)
    for r in rows:
        weeks[r["_date"] - datetime.timedelta(days=r["_date"].weekday())].append(r)
    for wk in sorted(weeks):
        s = stats(weeks[wk])
        if s["n"]:
            L.append(f"| {wk:%b %d} | {s['n']} | {pct(s['ocr_acc'])} | {pct(s['strict'])} | {s['ocr']} | {s['po']} |")
    L.append("")

    # ---- Daily (last 10)
    L.append("## Last 10 working days")
    L.append("")
    L.append("| Date | Orders | OCR accuracy | Strict accuracy | OCR | PO | SC | Rejected |")
    L.append("|---|---|---|---|---|---|---|---|")
    for d in reviewed_dates[-10:]:
        s = stats(by_date[d])
        L.append(f"| {d:%a %b %d} | {s['n']} | {pct(s['ocr_acc'])} | {pct(s['strict'])} | {s['ocr']} | {s['po']} | {s['sc']} | {s['rejected']} |")
    L.append("")

    # ---- Error categories
    def theme_counts(recs):
        c = Counter()
        for r in recs:
            for t in r["_themes"]:
                c[t] += 1
        return c

    ocr_l10 = [r for r in rows if r["_ocr"] and r["_date"] in last10]
    ocr_p20 = [r for r in rows if r["_ocr"] and r["_date"] in prior20]
    n_l10 = sum(1 for r in rows if r["_reviewed"] and r["_date"] in last10)
    n_p20 = sum(1 for r in rows if r["_reviewed"] and r["_date"] in prior20)
    tc_day = theme_counts([r for r in by_date[day] if r["_ocr"]])
    tc_l10, tc_p20 = theme_counts(ocr_l10), theme_counts(ocr_p20)

    L.append("## OCR error categories")
    L.append("")
    L.append("Themes are extracted from reviewer *AX Comments* on OCR-attributed orders "
             "(one order can hit several themes). Rate = flagged orders per 100 reviewed orders, "
             "so busy and quiet days compare fairly.")
    L.append("")
    L.append("| Theme | Focus day | Last 10 days | Rate /100 (last 10) | Rate /100 (prior 20) | Trend |")
    L.append("|---|---|---|---|---|---|")
    theme_rows = []
    for t in set(tc_l10) | set(tc_p20):
        r10 = tc_l10[t] / n_l10 * 100 if n_l10 else 0
        r20 = tc_p20[t] / n_p20 * 100 if n_p20 else 0
        theme_rows.append((t, r10, r20))
    theme_rows.sort(key=lambda x: -x[1])
    for t, r10, r20 in theme_rows:
        if r20 == 0 and r10 > 0:
            tr = "▲ new"
        elif r10 > r20 * 1.25 and r10 - r20 >= 0.2:
            tr = "▲ worse"
        elif r10 < r20 * 0.75 and r20 - r10 >= 0.2:
            tr = "▼ better"
        else:
            tr = "■ flat"
        L.append(f"| {t} | {tc_day[t]} | {tc_l10[t]} | {r10:.2f} | {r20:.2f} | {tr} |")
    L.append("")

    # PO side categories (not OCR, but useful for escalation to distributors)
    po_l10 = theme_counts([r for r in rows if r["_po"] and r["_date"] in last10])
    if po_l10:
        L.append("PO-side (distributor) issue themes, last 10 days: " + ", ".join(
            f"{t} ({c})" for t, c in po_l10.most_common(6)) + ".")
        L.append("")

    # ---- Focus-day detail
    L.append(f"## OCR issues on {day:%b %d}")
    L.append("")
    day_ocr = [r for r in by_date[day] if r["_ocr"]]
    if day_ocr:
        L.append("| Distributor | PO # | Theme(s) | Reviewer comment |")
        L.append("|---|---|---|---|")
        for r in sorted(day_ocr, key=lambda r: r["_dist"]):
            cm = re.sub(r"\s+", " ", norm(r.get("AX Comments"))).replace("|", "/")
            L.append(f"| {r['_dist']} | {norm(r.get('PO Number'))} | {', '.join(r['_themes'])} | {cm[:220]} |")
    else:
        L.append("No OCR-attributed issues logged.")
    L.append("")

    # ---- Accounts
    def dist_stats(dates):
        g = defaultdict(list)
        for r in rows:
            if r["_date"] in dates:
                g[r["_dist"]].append(r)
        return {k: stats(v) for k, v in g.items()}

    ds10, ds20 = dist_stats(last10), dist_stats(prior20)
    L.append("## Accounts needing attention (last 10 working days)")
    L.append("")
    L.append("Accounts with ≥8 reviewed orders in the last 10 days, worst OCR accuracy first.")
    L.append("")
    L.append("| Distributor | Orders | OCR accuracy | Prior 20 days | Change | Top OCR themes |")
    L.append("|---|---|---|---|---|---|")
    ranked = sorted(((k, s) for k, s in ds10.items() if s["n"] >= 8 and k != "(blank)"),
                    key=lambda x: (x[1]["ocr_acc"], -x[1]["n"]))
    worst = []
    for k, s in ranked[:12]:
        if s["ocr"] == 0:
            continue
        p = ds20.get(k)
        tc = theme_counts([r for r in rows if r["_dist"] == k and r["_ocr"] and r["_date"] in last10])
        top = ", ".join(f"{t} ({c})" for t, c in tc.most_common(3))
        L.append(f"| {k} | {s['n']} | {pct(s['ocr_acc'])} | {pct(p['ocr_acc']) if p and p['n'] else 'n/a'} | "
                 f"{delta(s['ocr_acc'], p['ocr_acc']) if p and p['n'] else 'n/a'} | {top} |")
        worst.append((k, s, tc))
    L.append("")

    # Biggest absolute OCR-issue contributors (volume matters for fixes)
    vol = Counter({k: s["ocr"] for k, s in ds10.items()})
    L.append("Largest sources of OCR issues by count (last 10 days): " + ", ".join(
        f"{k} ({c} of {ds10[k]['n']})" for k, c in vol.most_common(6) if c) + ".")
    L.append("")

    improving = sorted(((k, s, ds20[k]) for k, s in ds10.items()
                        if k in ds20 and s["n"] >= 8 and ds20[k]["n"] >= 8
                        and s["ocr_acc"] - ds20[k]["ocr_acc"] >= 5),
                       key=lambda x: -(x[1]["ocr_acc"] - x[2]["ocr_acc"]))
    if improving:
        L.append("Improving accounts (≥5 pts better than prior 20 days): " + ", ".join(
            f"{k} ({pct(p['ocr_acc'])} → {pct(s['ocr_acc'])})" for k, s, p in improving[:6]) + ".")
        L.append("")

    # ---- Associates
    L.append("## Reviewer coverage (last 10 days)")
    L.append("")
    L.append("| Processed by | Orders | OCR issues flagged | Flag rate |")
    L.append("|---|---|---|---|")
    ga = defaultdict(list)
    for r in rows:
        if r["_date"] in last10:
            ga[norm(r.get("Processed By")) or "(blank)"].append(r)
    for a, recs in sorted(ga.items(), key=lambda x: -len(x[1])):
        s = stats(recs)
        if s["n"]:
            L.append(f"| {a} | {s['n']} | {s['ocr']} | {100 - s['ocr_acc']:.1f}% |")
    L.append("")
    L.append("A much lower flag rate for one reviewer on similar volume can mean under-flagging, "
             "not better OCR — worth a spot check if gaps persist.")
    L.append("")

    # ---- Where to improve
    L.append("## Where improvement is needed")
    L.append("")
    i = 1
    for t, r10, r20 in theme_rows[:3]:
        ex = Counter(r["_dist"] for r in ocr_l10 if t in r["_themes"]).most_common(3)
        L.append(f"{i}. **{t}** — {tc_l10[t]} OCR flags in the last 10 days "
                 f"({r10:.2f}/100 orders vs {r20:.2f} before). Concentrated in: "
                 + ", ".join(f"{d} ({c})" for d, c in ex) + ".")
        i += 1
    rising = [x for x in theme_rows[3:] if x[1] > x[2] * 1.25 and x[1] - x[2] >= 0.2]
    for t, r10, r20 in rising[:2]:
        L.append(f"{i}. **{t}** is rising: {r20:.2f} → {r10:.2f} per 100 orders.")
        i += 1
    for k, s, tc in worst[:3]:
        top = tc.most_common(1)[0][0] if tc else "mixed"
        L.append(f"{i}. **{k}** — OCR accuracy {pct(s['ocr_acc'])} on {s['n']} orders; "
                 f"mostly *{top}*. Candidate for a distributor-specific template rule.")
        i += 1
    L.append("")
    return "\n".join(L)


def main():
    if len(sys.argv) not in (3, 4):
        print(__doc__)
        sys.exit(1)
    csv_path, out_path = sys.argv[1], sys.argv[2]
    run_date = sys.argv[3] if len(sys.argv) == 4 else datetime.date.today().isoformat()
    rows = load_rows(csv_path)
    report = render_report(rows, run_date)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(report)
    print(f"Wrote report to {out_path}")


if __name__ == "__main__":
    main()
