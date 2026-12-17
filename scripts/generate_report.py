#!/usr/bin/env python3
"""
Generates the Storm Creek daily OCR accuracy/error report from a CSV export
of the "Live Orders" sheet in the tracker spreadsheet:
https://docs.google.com/spreadsheets/d/1SGFQmGZ59tKD4tdWKG3o1acZsZtZM85kN3sbUKUSGH4

Usage:
    python3 generate_report.py <live_orders.csv> <output_report.md> [YYYY-MM-DD]

The optional date is the report date (defaults to today, UTC). The report
focuses on the latest logged day on or before that date, and compares it
against the previous days/weeks.

Required CSV columns (extra columns are ignored):
Date, Processed By, Order Status, PO Number, Product ID, Distributor,
AX Comments, Issue related
Optional: Secondary Cat for OCR Issue
"""
import csv
import datetime
import re
import sys
from collections import Counter, defaultdict

ACCURATE = "Accurate Orders"
OCR_CATS = ("OCR Issue", "OCR / Email Format")
PO_CATS = ("PO Issue",)
SC_CATS = ("Storm Creek Issue",)

# Recurring themes found in reviewer "AX Comments". A comment can match several.
THEME_BUCKETS = [
    ("Reporting Group / AIM / Facilis", r"report(ing)? group|\bRG\b|\bAIM\b|facilis"),
    ("STC (Ship To Credit)", r"\bSTC\b|state to credit|ship(ping)? to credit"),
    ("Ship To / Address", r"ship ?to\b|shipping address|address|secondline|second line"),
    ("Account Number", r"account (number|no|id)|acct"),
    ("Product ID / Part ID / Code", r"product (id|code)|part ?id|\bsku\b|invalid product|item code|"
                                    r"\b\d{3,4}[A-Z]{0,3}\b.*(instead|but system|captured as)"),
    ("Color", r"colou?r"),
    ("Size", r"\bsizes?\b|\b(XS|2XL|3XL|XL)\b"),
    ("Line split / duplicate lines", r"multiple lines|line record|duplicate line|unnecessary ocr|"
                                     r"lines? (was|were) not|split"),
    ("Quantity", r"\bqty\b|quantity"),
    ("Ship Method / Carrier", r"ship(ping)? method|carrier|\bups\b|fedex|ground"),
    ("PO Number", r"po (number|no)|po ?#"),
    ("PO Contact / Email", r"po contact|contact (name|email)|email"),
    ("Company Name", r"company name"),
    ("In-hands / Ship Date", r"in.?hands?|ship date|due date"),
    ("Not available in PPC (substitution)", r"not available|invalid|not sure"),
]
THEME_RX = [(n, re.compile(p, re.IGNORECASE)) for n, p in THEME_BUCKETS]


def parse_date(s):
    m, d, y = s.strip().split("/")
    return datetime.date(int(y), int(m), int(d))


def load_rows(csv_path):
    rows = []
    for r in csv.DictReader(open(csv_path, newline="", encoding="utf-8")):
        r = {k.strip() if k else k: (v or "").strip() for k, v in r.items()}
        if not r.get("Date"):
            continue
        try:
            r["_date"] = parse_date(r["Date"])
        except ValueError:
            continue
        r["_cat"] = classify(r)
        rows.append(r)
    return rows


def classify(r):
    ir = r.get("Issue related", "")
    status = r.get("Order Status", "").lower()
    if ir == ACCURATE:
        return "accurate"
    if ir in OCR_CATS:
        return "ocr"
    if ir in PO_CATS:
        return "po"
    if ir in SC_CATS:
        return "sc"
    if "reject" in status or "do not process" in status:
        return "rejected"
    if not ir and not r.get("AX Comments") and not r.get("Distributor"):
        return "blank"
    return "unclassified"


def themes_of(comment):
    return [n for n, rx in THEME_RX if rx.search(comment or "")]


def stats(recs):
    c = Counter(r["_cat"] for r in recs)
    scored = c["accurate"] + c["ocr"] + c["po"] + c["sc"]
    return dict(
        total=len(recs) - c["blank"], scored=scored, accurate=c["accurate"],
        ocr=c["ocr"], po=c["po"], sc=c["sc"], rejected=c["rejected"],
        unclassified=c["unclassified"],
        acc=(c["accurate"] / scored * 100) if scored else None,
        # Share of orders that were *not* hit by an OCR/system error — this is
        # the number the dev team directly controls.
        ocr_acc=((scored - c["ocr"]) / scored * 100) if scored else None,
    )


def pct(x):
    return "n/a" if x is None else f"{x:.1f}%"


def delta(a, b):
    if a is None or b is None:
        return "n/a"
    d = a - b
    arrow = "▲" if d > 0.05 else ("▼" if d < -0.05 else "■")
    return f"{arrow} {d:+.1f} pts"


def week_start(d):
    return d - datetime.timedelta(days=d.weekday())


def md_escape(s):
    return (s or "").replace("|", "/").replace("\n", " ").strip()


def render_report(rows, report_date):
    rows = [r for r in rows if r["_date"] <= report_date]
    by_date = defaultdict(list)
    for r in rows:
        by_date[r["_date"]].append(r)
    days = sorted(d for d in by_date if stats(by_date[d])["scored"] > 0)
    if not days:
        return f"# Storm Creek OCR Daily Report — {report_date}\n\nNo logged orders found.\n"

    latest = days[-1]
    prev_day = days[-2] if len(days) > 1 else None
    last7 = days[-7:]
    prior7 = days[-14:-7]
    rows_today = by_date[latest]
    rows_l7 = [r for d in last7 for r in by_date[d]]
    rows_p7 = [r for d in prior7 for r in by_date[d]]

    s_today = stats(rows_today)
    s_prev = stats(by_date[prev_day]) if prev_day else None
    s_l7 = stats(rows_l7)
    s_p7 = stats(rows_p7) if rows_p7 else None
    s_all = stats(rows)

    L = []
    w = L.append
    w(f"# Storm Creek OCR Daily Report — {report_date}")
    w("")
    w(f"Latest logged day: **{latest}** · Data window: {days[0]} → {latest} "
      f"({len(days)} working days, {s_all['scored']:,} scored orders)")
    if latest < report_date - datetime.timedelta(days=4):
        w("")
        w(f"> ⚠️ No new orders logged since {latest}. The sheet may not have been updated.")
    w("")

    # ---------------- Headline ----------------
    w("## Headline")
    w("")
    w("| Metric | Latest day | Prev day | Last 7 days | Prior 7 days | 7d vs prior 7d |")
    w("|---|---|---|---|---|---|")
    w(f"| Overall accuracy | **{pct(s_today['acc'])}** ({s_today['accurate']}/{s_today['scored']}) | "
      f"{pct(s_prev['acc']) if s_prev else 'n/a'} | {pct(s_l7['acc'])} | "
      f"{pct(s_p7['acc']) if s_p7 else 'n/a'} | {delta(s_l7['acc'], s_p7['acc'] if s_p7 else None)} |")
    w(f"| OCR accuracy (excl. PO / Storm Creek issues) | **{pct(s_today['ocr_acc'])}** | "
      f"{pct(s_prev['ocr_acc']) if s_prev else 'n/a'} | {pct(s_l7['ocr_acc'])} | "
      f"{pct(s_p7['ocr_acc']) if s_p7 else 'n/a'} | "
      f"{delta(s_l7['ocr_acc'], s_p7['ocr_acc'] if s_p7 else None)} |")
    w(f"| OCR issues | {s_today['ocr']} | {s_prev['ocr'] if s_prev else 'n/a'} | {s_l7['ocr']} | "
      f"{s_p7['ocr'] if s_p7 else 'n/a'} | |")
    w(f"| PO issues (customer PO problems) | {s_today['po']} | {s_prev['po'] if s_prev else 'n/a'} | "
      f"{s_l7['po']} | {s_p7['po'] if s_p7 else 'n/a'} | |")
    w(f"| Storm Creek issues | {s_today['sc']} | {s_prev['sc'] if s_prev else 'n/a'} | {s_l7['sc']} | "
      f"{s_p7['sc'] if s_p7 else 'n/a'} | |")
    w(f"| Files rejected / unclassified | {s_today['rejected']} / {s_today['unclassified']} | "
      f"{(str(s_prev['rejected']) + ' / ' + str(s_prev['unclassified'])) if s_prev else 'n/a'} | "
      f"{s_l7['rejected']} / {s_l7['unclassified']} | "
      f"{(str(s_p7['rejected']) + ' / ' + str(s_p7['unclassified'])) if s_p7 else 'n/a'} | |")
    w("")
    w("_Accuracy = Accurate Orders ÷ orders tagged Accurate/OCR/PO/Storm Creek. "
      "Rejected files and untagged rows are excluded from the denominator._")
    w("")

    # ---------------- Focus areas (auto) ----------------
    flagged_l7 = [r for r in rows_l7 if r["_cat"] in ("ocr", "po", "sc")]
    flagged_p7 = [r for r in rows_p7 if r["_cat"] in ("ocr", "po", "sc")]
    ocr_l7 = [r for r in rows_l7 if r["_cat"] == "ocr"]
    ocr_p7 = [r for r in rows_p7 if r["_cat"] == "ocr"]
    th_ocr_l7 = Counter(t for r in ocr_l7 for t in themes_of(r.get("AX Comments")))
    th_ocr_p7 = Counter(t for r in ocr_p7 for t in themes_of(r.get("AX Comments")))
    th_all_l7 = Counter(t for r in flagged_l7 for t in themes_of(r.get("AX Comments")))
    th_all_p7 = Counter(t for r in flagged_p7 for t in themes_of(r.get("AX Comments")))

    dist_l14 = defaultdict(list)
    for d in days[-14:]:
        for r in by_date[d]:
            if r.get("Distributor"):
                dist_l14[r["Distributor"]].append(r)

    w("## Where improvement is needed (auto-generated)")
    w("")
    n = 1
    for theme, cnt in th_ocr_l7.most_common(3):
        prev = th_ocr_p7.get(theme, 0)
        trend = "rising" if cnt > prev else ("falling" if cnt < prev else "flat")
        w(f"{n}. **OCR – {theme}**: {cnt} OCR errors in the last 7 days "
          f"(prior 7 days: {prev}, {trend}).")
        n += 1
    worst = []
    for dist, recs in dist_l14.items():
        s = stats(recs)
        if s["scored"] >= 8 and s["ocr"] >= 2:
            worst.append((s["ocr_acc"], dist, s))
    worst.sort()
    for ocr_acc, dist, s in worst[:3]:
        w(f"{n}. **Account – {dist}**: {s['ocr']} OCR errors in {s['scored']} orders over the last "
          f"14 days (OCR accuracy {pct(ocr_acc)}). Candidate for distributor-specific fine-tuning.")
        n += 1
    if s_l7["po"] and s_l7["po"] >= s_l7["ocr"]:
        po_l7 = [r for r in rows_l7 if r["_cat"] == "po"]
        top_po = Counter(t for r in po_l7 for t in themes_of(r.get("AX Comments"))).most_common(2)
        tp = ", ".join(f"{t} ({c})" for t, c in top_po) or "mixed"
        w(f"{n}. **PO issues outnumber OCR issues** ({s_l7['po']} vs {s_l7['ocr']} in 7 days); "
          f"mostly {tp}. These are customer-PO problems, consider default/fallback rules.")
        n += 1
    w("")

    # ---------------- Latest day detail ----------------
    w(f"## Latest day ({latest}) — every flagged order")
    w("")
    flagged_today = [r for r in rows_today if r["_cat"] in ("ocr", "po", "sc", "rejected", "unclassified")]
    if not flagged_today:
        w("No flagged orders. 🎉")
    else:
        order = {"ocr": 0, "sc": 1, "po": 2, "unclassified": 3, "rejected": 4}
        flagged_today.sort(key=lambda r: (order[r["_cat"]], r.get("Distributor", "")))
        w("| Category | Distributor | PO # | Product | Theme(s) | Reviewer comment |")
        w("|---|---|---|---|---|---|")
        label = {"ocr": "OCR", "po": "PO", "sc": "Storm Creek", "rejected": "Rejected",
                 "unclassified": "Untagged"}
        for r in flagged_today:
            w(f"| {label[r['_cat']]} | {md_escape(r.get('Distributor')) or '—'} | "
              f"{md_escape(r.get('PO Number'))} | {md_escape(r.get('Product ID'))} | "
              f"{', '.join(themes_of(r.get('AX Comments'))) or '—'} | "
              f"{md_escape(r.get('AX Comments'))[:220] or '—'} |")
    w("")

    # ---------------- Daily trend ----------------
    w("## Daily trend (last 15 working days)")
    w("")
    w("| Date | Orders | Accuracy | OCR accuracy | OCR | PO | Storm Creek | Rejected |")
    w("|---|---|---|---|---|---|---|---|")
    for d in days[-15:]:
        s = stats(by_date[d])
        w(f"| {d} | {s['scored']} | {pct(s['acc'])} | {pct(s['ocr_acc'])} | {s['ocr']} | {s['po']} | "
          f"{s['sc']} | {s['rejected']} |")
    w("")

    # ---------------- Weekly trend ----------------
    by_week = defaultdict(list)
    for r in rows:
        by_week[week_start(r["_date"])].append(r)
    weeks = sorted(by_week)
    w("## Weekly trend")
    w("")
    w("| Week of | Orders | Accuracy | OCR accuracy | OCR | PO | Storm Creek |")
    w("|---|---|---|---|---|---|---|")
    for wk in weeks[-10:]:
        s = stats(by_week[wk])
        w(f"| {wk} | {s['scored']} | {pct(s['acc'])} | {pct(s['ocr_acc'])} | {s['ocr']} | {s['po']} | {s['sc']} |")
    w("")

    # ---------------- Error categorization ----------------
    w("## Error categorization — last 7 days vs prior 7 days")
    w("")
    w(f"Flagged orders: {len(flagged_l7)} (last 7d) vs {len(flagged_p7)} (prior 7d). "
      "Themes are pulled from reviewer comments; one order can carry several.")
    w("")
    w("| Theme | OCR (7d) | OCR (prior 7d) | All flagged (7d) | All flagged (prior 7d) | Change |")
    w("|---|---|---|---|---|---|")
    names = sorted(set(th_all_l7) | set(th_all_p7), key=lambda t: (-th_all_l7.get(t, 0), t))
    for t in names:
        a, b = th_all_l7.get(t, 0), th_all_p7.get(t, 0)
        ch = "▲" if a > b else ("▼" if a < b else "■")
        w(f"| {t} | {th_ocr_l7.get(t, 0)} | {th_ocr_p7.get(t, 0)} | {a} | {b} | {ch} {a - b:+d} |")
    untagged = sum(1 for r in flagged_l7 if not themes_of(r.get("AX Comments")))
    w(f"| _(no theme matched)_ | | | {untagged} | | |")
    w("")

    sec = Counter()
    for r in ocr_l7:
        v = r.get("Secondary Cat for OCR Issue", "")
        if v and v.lower() != "accurate orders":
            sec[v.strip().capitalize()] += 1
    if sec:
        w("Reviewer-assigned secondary category for OCR issues (last 7 days):")
        w("")
        w("| Secondary category | Count |")
        w("|---|---|")
        for k, v in sec.most_common(10):
            w(f"| {k} | {v} |")
        w("")

    # ---------------- Distributor trend ----------------
    w("## Accounts / distributors — last 14 days")
    w("")
    w("Accounts with ≥8 orders in the last 14 days, worst OCR accuracy first. "
      "\"Prev 30d\" is the 30 working days before that, for trend.")
    w("")
    prev_days = days[-44:-14]
    dist_prev = defaultdict(list)
    for d in prev_days:
        for r in by_date[d]:
            if r.get("Distributor"):
                dist_prev[r["Distributor"]].append(r)
    table = []
    for dist, recs in dist_l14.items():
        s = stats(recs)
        if s["scored"] < 8:
            continue
        sp = stats(dist_prev.get(dist, []))
        issue_days = len({r["_date"] for r in recs if r["_cat"] in ("ocr", "po", "sc")})
        top = Counter(t for r in recs if r["_cat"] in ("ocr", "po", "sc")
                      for t in themes_of(r.get("AX Comments"))).most_common(2)
        table.append((s["ocr_acc"], s["acc"], dist, s, sp, issue_days, top))
    table.sort(key=lambda x: (x[0], x[1]))
    w("| Distributor | Orders | Accuracy | OCR accuracy | Prev 30d accuracy | Trend | Days w/ issues | Top themes |")
    w("|---|---|---|---|---|---|---|---|")
    for ocr_acc, acc, dist, s, sp, idays, top in table[:15]:
        w(f"| {md_escape(dist)} | {s['scored']} | {pct(acc)} | {pct(ocr_acc)} | {pct(sp['acc'])} | "
          f"{delta(acc, sp['acc'])} | {idays} | {', '.join(f'{t} ({c})' for t, c in top) or '—'} |")
    w("")

    # Repeat offenders: same distributor + same theme, OCR errors on 2+ separate days in 14d
    combo = defaultdict(set)
    for dist, recs in dist_l14.items():
        for r in recs:
            if r["_cat"] == "ocr":
                for t in themes_of(r.get("AX Comments")):
                    combo[(dist, t)].add(r["_date"])
    repeats = sorted(((len(v), k) for k, v in combo.items() if len(v) >= 2), reverse=True)
    if repeats:
        w("### Repeat OCR patterns (same account + same error on 2+ days, last 14 days)")
        w("")
        w("| Distributor | Error theme | Days seen |")
        w("|---|---|---|")
        for nd, (dist, t) in repeats[:12]:
            w(f"| {md_escape(dist)} | {t} | {nd} |")
        w("")

    # ---------------- Associates ----------------
    by_assoc = defaultdict(list)
    for r in rows_l7:
        if r.get("Processed By"):
            by_assoc[r["Processed By"]].append(r)
    if by_assoc:
        w("## Reviewers — last 7 days")
        w("")
        w("| Processed By | Orders | Accuracy | OCR issues | PO issues |")
        w("|---|---|---|---|---|")
        for a, recs in sorted(by_assoc.items(), key=lambda kv: -len(kv[1])):
            s = stats(recs)
            w(f"| {md_escape(a)} | {s['scored']} | {pct(s['acc'])} | {s['ocr']} | {s['po']} |")
        w("")

    return "\n".join(L)


def main():
    if len(sys.argv) not in (3, 4):
        print(__doc__)
        sys.exit(1)
    csv_path, out_path = sys.argv[1], sys.argv[2]
    report_date = (datetime.date.fromisoformat(sys.argv[3]) if len(sys.argv) == 4
                   else datetime.datetime.utcnow().date())
    rows = load_rows(csv_path)
    report = render_report(rows, report_date)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(report)
    print(f"Wrote report to {out_path}")


if __name__ == "__main__":
    main()
