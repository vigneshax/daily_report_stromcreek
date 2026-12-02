#!/usr/bin/env python3
"""
Generates the Storm Creek daily OCR accuracy/error report from a CSV export
of the "Live Orders" sheet in the tracker spreadsheet:
https://docs.google.com/spreadsheets/d/1SGFQmGZ59tKD4tdWKG3o1acZsZtZM85kN3sbUKUSGH4

Usage:
    python3 generate_report.py <live_orders.csv> <output_report.md> [YYYY-MM-DD]

The optional date is the run date (defaults to today). The report focuses on
the latest *reviewed* day on or before the run date (a day is treated as
reviewed when at least half of its rows have an "Issue related" value), and
compares it against the trailing 5 and 20 working days.

Required columns (others are ignored):
Date, Processed By, PO Number, Distributor, AX Comments, Issue related
Optional: Secondary Cat for OCR Issue, Order Status, Message ID
"""
import csv
import re
import sys
import datetime
from collections import Counter, defaultdict

ACCURATE = "Accurate Orders"
# Values of "Issue related" that count as an error. Anything else non-blank
# that is not ACCURATE is also treated as an error (new labels show up over time).
KNOWN_ERROR_TYPES = ("OCR Issue", "PO Issue", "OCR / Email Format", "Storm Creek Issue")

# Ordered: first match wins for the *primary* category; all matches are counted
# for the multi-label theme table.
THEMES = [
    ("Account number / shipping acct", r"account num|acc(oun)?t\s*(no|#|id)|\bacct\b|shipper number|shipping account|live api"),
    ("Ship-to captured as company name", r"both ship ?to and company|ship ?to and company name"),
    ("Ship method / carrier", r"ship(ping)? method|carrier|\bups\b|fedex|ground"),
    ("Ship-to / address", r"ship ?to|shipping address|address|drop ?ship|split ship|second ?line"),
    ("Order type", r"order type"),
    ("PSST", r"\bpsst\b"),
    ("Reporting group / STC", r"reporting group|\bRG\b|\bAIM\b|facilis|\bSTC\b|state to credit"),
    ("Color not in PPC / color mapping", r"not available in ppc|\bcolou?rs?\b|\bjet ?gr[ae]y|\bjet/bl|\bblack\b|\bnavy\b|\bbrown\b|\bgreen\b|\bred\b|\bmaroon\b|\bcharcoal\b|\bnickel\b|\bgr[ae]y\b"),
    ("Size", r"\bsize\b|\b(xs|s|m|l|xl|2xl|3xl)\b(?= for| is)"),
    ("Part ID / product code / line", r"part ?id|product ?(id|code)|\bsku\b|line record|line item|\b\d{4}s?\b product|product \d{4}"),
    ("Quantity", r"\bqty\b|quantity"),
    ("PO number", r"po ?(number|no|#)"),
    ("PO total / price", r"po total|price|total"),
    ("PO contact", r"po contact|contact email|po mail"),
    ("Company name", r"company name"),
    ("Hangtag / decoration / proof", r"hang ?tag|proof|decoration|logo|imprint method"),
]
OTHER = "Other / unclassified"
DUPLICATE_RE = re.compile(r"^\s*duplicate\s*$", re.I)


def parse_date(s):
    m, d, y = s.strip().split("/")
    return datetime.date(int(y), int(m), int(d))


def load_rows(csv_path):
    rows = []
    for r in csv.DictReader(open(csv_path, newline="", encoding="utf-8")):
        r = {k.strip() if k else k: (v or "") for k, v in r.items()}
        if not r.get("Date", "").strip():
            continue
        try:
            r["_date"] = parse_date(r["Date"])
        except ValueError:
            continue
        r["_issue"] = r.get("Issue related", "").strip()
        r["_comment"] = r.get("AX Comments", "").strip()
        r["_dist"] = r.get("Distributor", "").strip()
        r["_dup"] = bool(DUPLICATE_RE.match(r["_comment"]))
        rows.append(r)
    return rows


def is_reviewed(r):
    return bool(r["_issue"]) and not r["_dup"]


def is_error(r):
    return is_reviewed(r) and r["_issue"] != ACCURATE


def themes_for(comment):
    hits = [name for name, pat in THEMES if re.search(pat, comment, re.I)]
    if "Ship-to captured as company name" in hits:
        hits = [h for h in hits if h not in ("Company name", "Ship-to / address")
                or re.search(r"address", comment, re.I) and h == "Ship-to / address"]
    return hits or [OTHER]


def stats(rows):
    rev = [r for r in rows if is_reviewed(r)]
    err = [r for r in rev if r["_issue"] != ACCURATE]
    n = len(rev)
    by_type = Counter(r["_issue"] for r in err)
    return dict(n=n, acc=n - len(err), err=len(err),
                pct=((n - len(err)) / n * 100) if n else None,
                by_type=by_type)


def fmt_pct(p):
    return "—" if p is None else f"{p:.1f}%"


def delta(a, b):
    if a is None or b is None:
        return "—"
    d = a - b
    arrow = "▲" if d > 0.05 else ("▼" if d < -0.05 else "→")
    return f"{arrow} {d:+.1f} pts"


def theme_counts(err_rows):
    c = Counter()
    for r in err_rows:
        for t in set(themes_for(r["_comment"])):
            c[t] += 1
    return c


def render_report(rows, run_date):
    by_date = defaultdict(list)
    for r in rows:
        by_date[r["_date"]].append(r)
    dates = sorted(d for d in by_date if d <= run_date)

    def reviewed_share(d):
        recs = by_date[d]
        return sum(1 for r in recs if r["_issue"] or r["_dup"]) / len(recs)

    full_days = [d for d in dates if reviewed_share(d) >= 0.5]
    if not full_days:
        return f"# Storm Creek OCR Daily Report — {run_date}\n\nNo reviewed data found.\n"
    day = full_days[-1]
    idx = full_days.index(day)
    prev5 = full_days[max(0, idx - 5):idx]
    prev20 = full_days[max(0, idx - 20):idx]
    unreviewed_days = [d for d in dates if d > day]

    day_rows = by_date[day]
    p5_rows = [r for d in prev5 for r in by_date[d]]
    p20_rows = [r for d in prev20 for r in by_date[d]]
    all_rows = [r for d in full_days for r in by_date[d]]

    s_day, s5, s20, s_all = stats(day_rows), stats(p5_rows), stats(p20_rows), stats(all_rows)
    day_err = [r for r in day_rows if is_error(r)]
    p5_err = [r for r in p5_rows if is_error(r)]
    p20_err = [r for r in p20_rows if is_error(r)]
    th_day, th5, th20 = theme_counts(day_err), theme_counts(p5_err), theme_counts(p20_err)

    L = []
    L.append(f"# Storm Creek OCR Daily Report — {run_date}")
    L.append("")
    L.append(f"Source: *Live Orders* tab of the tracker sheet. Report day = **{day}** "
             f"(latest reviewed day). Baselines: previous 5 working days "
             f"({prev5[0] if prev5 else '—'} → {prev5[-1] if prev5 else '—'}) and previous 20 working days.")
    if unreviewed_days:
        pend = ", ".join(f"{d} ({len(by_date[d])} rows)" for d in unreviewed_days)
        L.append(f"Not yet reviewed (excluded): {pend}.")
    L.append("")
    L.append("Accuracy = Accurate Orders ÷ reviewed orders (rows with an *Issue related* value; "
             "`Duplicate` rows and blank rows are excluded).")
    L.append("")

    # ---- Headline
    L.append("## 1. Headline")
    L.append("")
    L.append("| Window | Reviewed orders | Accurate | Errors | Accuracy | vs report day |")
    L.append("|---|---|---|---|---|---|")
    L.append(f"| **{day}** | {s_day['n']} | {s_day['acc']} | {s_day['err']} | **{fmt_pct(s_day['pct'])}** | |")
    L.append(f"| Prev 5 days | {s5['n']} | {s5['acc']} | {s5['err']} | {fmt_pct(s5['pct'])} | {delta(s_day['pct'], s5['pct'])} |")
    L.append(f"| Prev 20 days | {s20['n']} | {s20['acc']} | {s20['err']} | {fmt_pct(s20['pct'])} | {delta(s_day['pct'], s20['pct'])} |")
    L.append(f"| All time ({full_days[0]} →) | {s_all['n']} | {s_all['acc']} | {s_all['err']} | {fmt_pct(s_all['pct'])} | {delta(s_day['pct'], s_all['pct'])} |")
    L.append("")
    types = sorted(set(s_day["by_type"]) | set(s5["by_type"]) | set(KNOWN_ERROR_TYPES[:2]))
    L.append("Error split by *Issue related* (share of reviewed orders):")
    L.append("")
    L.append(f"| Error type | {day} | Prev 5 days | Prev 20 days |")
    L.append("|---|---|---|---|")
    for t in types:
        def sh(s):
            return f"{s['by_type'].get(t,0)} ({s['by_type'].get(t,0)/s['n']*100:.1f}%)" if s["n"] else "—"
        L.append(f"| {t} | {sh(s_day)} | {sh(s5)} | {sh(s20)} |")
    L.append("")

    # ---- Error categories
    L.append("## 2. Error categories (from reviewer comments)")
    L.append("")
    L.append("Each flagged order is tagged with every theme its *AX Comments* mention, so columns can sum to more than the error count. "
             "Rate = orders with that theme per 100 reviewed orders, so days with different volumes compare fairly.")
    L.append("")
    L.append(f"| Category | {day} | Rate/100 | Prev 5d rate/100 | Prev 20d rate/100 | Trend vs 20d |")
    L.append("|---|---|---|---|---|---|")
    names = [n for n, _ in THEMES] + [OTHER]
    def rate(c, s, n):
        return c.get(n, 0) / s["n"] * 100 if s["n"] else 0
    ordered = sorted(names, key=lambda n: (-th_day.get(n, 0), -th20.get(n, 0)))
    for n in ordered:
        if not (th_day.get(n) or th5.get(n) or th20.get(n)):
            continue
        rd, r5, r20 = rate(th_day, s_day, n), rate(th5, s5, n), rate(th20, s20, n)
        trend = "worse" if rd > r20 * 1.5 and th_day.get(n, 0) >= 2 else ("better" if rd < r20 * 0.5 else "flat")
        L.append(f"| {n} | {th_day.get(n,0)} | {rd:.2f} | {r5:.2f} | {r20:.2f} | {trend} |")
    L.append("")

    # ---- Distributors
    L.append("## 3. Account / distributor trends")
    L.append("")
    L.append(f"### 3a. Accounts with errors on {day}")
    L.append("")
    L.append(f"| Distributor | Orders on {day} | Errors | Prev 20d orders | Prev 20d accuracy | Error themes today |")
    L.append("|---|---|---|---|---|---|")
    d_day = defaultdict(list)
    for r in day_rows:
        d_day[r["_dist"] or "(blank)"].append(r)
    d20 = defaultdict(list)
    for r in p20_rows:
        d20[r["_dist"] or "(blank)"].append(r)
    flagged = [(k, v) for k, v in d_day.items() if any(is_error(r) for r in v)]
    flagged.sort(key=lambda kv: -sum(is_error(r) for r in kv[1]))
    for k, v in flagged:
        e = [r for r in v if is_error(r)]
        s = stats(d20.get(k, []))
        th = Counter(t for r in e for t in set(themes_for(r["_comment"])))
        L.append(f"| {k} | {stats(v)['n']} | {len(e)} | {s['n']} | {fmt_pct(s['pct'])} | "
                 f"{', '.join(f'{t} ×{c}' if c > 1 else t for t, c in th.most_common())} |")
    L.append("")

    # Movers: last 5 days (incl. report day) vs 20 days before that.
    recent_days = full_days[max(0, idx - 4):idx + 1]
    base_days = full_days[max(0, idx - 24):max(0, idx - 4)]
    rec = defaultdict(list)
    base = defaultdict(list)
    for d in recent_days:
        for r in by_date[d]:
            rec[r["_dist"]].append(r)
    for d in base_days:
        for r in by_date[d]:
            base[r["_dist"]].append(r)
    movers = []
    for k, v in rec.items():
        if not k:
            continue
        sr, sb = stats(v), stats(base.get(k, []))
        if sr["n"] >= 8 and sb["n"] >= 15:
            movers.append((sr["pct"] - sb["pct"], k, sr, sb))
    movers.sort()
    L.append(f"### 3b. Biggest movers — last 5 days ({recent_days[0]} → {day}) vs the 20 days before")
    L.append("")
    L.append("Only accounts with ≥8 reviewed orders recently and ≥15 in the baseline.")
    L.append("")
    L.append("| Distributor | Recent orders | Recent accuracy | Baseline orders | Baseline accuracy | Change |")
    L.append("|---|---|---|---|---|---|")
    shown = movers[:8] + [m for m in movers[-4:] if m[0] > 0 and m not in movers[:8]]
    for dlt, k, sr, sb in shown:
        L.append(f"| {k} | {sr['n']} | {fmt_pct(sr['pct'])} | {sb['n']} | {fmt_pct(sb['pct'])} | {delta(sr['pct'], sb['pct'])} |")
    L.append("")

    # Chronic offenders over the last 20 days incl. report day
    win = full_days[max(0, idx - 19):idx + 1]
    w = defaultdict(list)
    for d in win:
        for r in by_date[d]:
            w[r["_dist"]].append(r)
    chronic = []
    for k, v in w.items():
        s = stats(v)
        if k and s["n"] >= 20:
            chronic.append((s["pct"], k, s, Counter(t for r in v if is_error(r) for t in set(themes_for(r["_comment"])))))
    chronic.sort()
    L.append(f"### 3c. Persistently weakest accounts — last 20 working days ({win[0]} → {day}, ≥20 orders)")
    L.append("")
    L.append("| Distributor | Orders | Errors | Accuracy | Top error themes |")
    L.append("|---|---|---|---|---|")
    for p, k, s, th in chronic[:10]:
        L.append(f"| {k} | {s['n']} | {s['err']} | {fmt_pct(p)} | {', '.join(f'{t} ({c})' for t, c in th.most_common(3))} |")
    L.append("")

    # ---- Daily & weekly trend
    L.append("## 4. Accuracy trend")
    L.append("")
    L.append("### Last 15 working days")
    L.append("")
    L.append("| Date | Reviewed | Accuracy | OCR Issue | PO Issue | Other errors |")
    L.append("|---|---|---|---|---|---|")
    for d in full_days[max(0, idx - 14):idx + 1]:
        s = stats(by_date[d])
        o = s["err"] - s["by_type"].get("OCR Issue", 0) - s["by_type"].get("PO Issue", 0)
        L.append(f"| {d} | {s['n']} | {fmt_pct(s['pct'])} | {s['by_type'].get('OCR Issue',0)} | {s['by_type'].get('PO Issue',0)} | {o} |")
    L.append("")
    L.append("### Weekly")
    L.append("")
    L.append("| Week starting | Reviewed | Accuracy | OCR Issue % | PO Issue % |")
    L.append("|---|---|---|---|---|")
    wk = defaultdict(list)
    for d in full_days:
        wk[d - datetime.timedelta(days=d.weekday())].extend(by_date[d])
    for k in sorted(wk):
        s = stats(wk[k])
        L.append(f"| {k} | {s['n']} | {fmt_pct(s['pct'])} | "
                 f"{s['by_type'].get('OCR Issue',0)/s['n']*100:.1f}% | {s['by_type'].get('PO Issue',0)/s['n']*100:.1f}% |")
    L.append("")

    # ---- Associates
    L.append(f"## 5. Reviewer volume on {day}")
    L.append("")
    L.append("| Processed By | Reviewed | Errors flagged | Flag rate | Prev 20d flag rate |")
    L.append("|---|---|---|---|---|")
    a_day = defaultdict(list)
    a20 = defaultdict(list)
    for r in day_rows:
        a_day[r.get("Processed By", "").strip() or "(blank)"].append(r)
    for r in p20_rows:
        a20[r.get("Processed By", "").strip() or "(blank)"].append(r)
    for k, v in sorted(a_day.items(), key=lambda kv: -len(kv[1])):
        s, sb = stats(v), stats(a20.get(k, []))
        fr = (s["err"] / s["n"] * 100) if s["n"] else None
        fb = (sb["err"] / sb["n"] * 100) if sb["n"] else None
        L.append(f"| {k} | {s['n']} | {s['err']} | {fmt_pct(fr)} | {fmt_pct(fb)} |")
    L.append("")
    L.append("A flag rate far from a reviewer's own baseline can mean inconsistent review, not only extraction changes.")
    L.append("")

    # ---- Error log
    L.append(f"## 6. Full error log for {day}")
    L.append("")
    L.append("| Distributor | PO Number | Type | Category | Reviewer comment |")
    L.append("|---|---|---|---|---|")
    for r in sorted(day_err, key=lambda r: (themes_for(r["_comment"])[0], r["_dist"])):
        c = r["_comment"].replace("|", "/").replace("\n", " ")
        L.append(f"| {r['_dist']} | {r.get('PO Number','').strip()} | {r['_issue']} | {themes_for(r['_comment'])[0]} | {c} |")
    blanks = [r for r in day_rows if not r["_issue"] and not r["_dup"]]
    if blanks:
        L.append("")
        L.append(f"{len(blanks)} row(s) on {day} have no *Issue related* label and are excluded: "
                 + "; ".join(f"{r['_dist'] or '(no distributor)'} — {r['_comment'] or '(no comment)'}" for r in blanks))
    L.append("")
    return "\n".join(L), dict(day=day, s_day=s_day, s5=s5, s20=s20, th_day=th_day, th20=th20,
                              movers=movers, chronic=chronic, flagged=flagged)


def main():
    if len(sys.argv) not in (3, 4):
        print(__doc__)
        sys.exit(1)
    csv_path, out_path = sys.argv[1], sys.argv[2]
    run_date = (datetime.date.fromisoformat(sys.argv[3]) if len(sys.argv) == 4
                else datetime.date.today())
    rows = load_rows(csv_path)
    report, _ = render_report(rows, run_date)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(report)
    print(f"Wrote report to {out_path}")


if __name__ == "__main__":
    main()
