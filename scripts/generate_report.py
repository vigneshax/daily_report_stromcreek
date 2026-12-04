#!/usr/bin/env python3
"""
Storm Creek daily OCR accuracy report.

Reads a CSV export of the "Live Orders" tab of the tracker spreadsheet
(https://docs.google.com/spreadsheets/d/1SGFQmGZ59tKD4tdWKG3o1acZsZtZM85kN3sbUKUSGH4)
and writes a Markdown report focused on the latest logged day, with trends
over the trailing 7 / 30 logged days and by account (distributor).

Usage:
    python3 generate_report.py <live_orders.csv> <output_report.md> [--day M/D/YYYY]

Required columns (others are ignored): Date, Processed By, Order Status,
Distributor, AX Comments, Issue related. Optional: Week#, PO Number,
Secondary Cat for OCR Issue.

Definitions
- Reviewed order: any row with a Date whose Order Status is not a rejection
  (File Rejected / Rejected / Do not process) and whose comment is not "Duplicate".
- Overall accuracy: "Accurate Orders" / reviewed orders.
- OCR accuracy: 1 - (OCR Issue + OCR / Email Format) / reviewed orders.
  This is the number the OCR team owns; PO Issue / Storm Creek Issue are
  problems in the source PO or on the client side.
"""
import csv
import datetime
import re
import sys
from collections import Counter, defaultdict

OCR_LABELS = {"OCR Issue", "OCR / Email Format"}
PO_LABELS = {"PO Issue"}
SC_LABELS = {"Storm Creek Issue"}
REJECT_STATUSES = {"file rejected", "rejected", "do not process"}

# Field-level error taxonomy, matched against AX Comments of OCR-flagged rows.
# Order matters only for display; a row can hit several categories.
FIELD_CATEGORIES = [
    ("Contact name in Ship To + Company Name", r"both ship ?to and company|in both.*company name"),
    ("Unnecessary text captured (Ref/Attn/etc.)", r"unnecessar|\bextra\b|\bref\s*:|should not (be )?captured"),
    ("Ship To / shipping address", r"ship\s?-?to|shipping address|\baddress\b"),
    ("Account / shipper number", r"account|\bacct\b|shipper number|shipping id"),
    ("PO contact / email", r"po contact|po mail|mail id|contact name"),
    ("PSST / PG flags", r"\bpsst\b|\bpg\s*:"),
    ("Part ID / Product ID / line items", r"part ?id|product id|product (was|were) captured|product code|product details|description captures|system captures? \d|captured \d|\bsku\b|\bline ?\d|\bitem\b|\blines?\b"),
    ("Product color", r"colou?r|jet ?gr|/bl?k|\bjt\b"),
    ("Product size", r"\bsizes?\b|\bxl\b|\b[2-6]xl\b"),
    ("Quantity", r"\bqty\b|quantity"),
    ("Shipping method / carrier", r"ship(ping)? method|carrier|\bups\b|fedex|ground"),
    ("Order type", r"order type"),
    ("PO number", r"po ?(number|nuber|no\b|#)"),
    ("PO total / pricing", r"po total|price|pricing|\bff\b|first fill"),
    ("RG / STC / AIM (reporting group)", r"\brg\b|\bstc\b|reporting group|\baim\b|state to credit"),
    ("In-hands / ship date", r"in.?hands|ship ?date|due date|\bdate\b|\d+ ?am\b|next day"),
    ("Company name", r"company name"),
    ("Email-format PO", r"email"),
]


def parse_date(s):
    m, d, y = s.strip().split("/")
    return datetime.date(int(y), int(m), int(d))


def load_rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if (r.get("Date") or "").strip()]
    out = []
    for r in rows:
        r = {k.strip() if k else k: (v if isinstance(v, str) else "").strip() for k, v in r.items()}
        try:
            r["_date"] = parse_date(r["Date"])
        except ValueError:
            continue
        status = r.get("Order Status", "").lower()
        comment = r.get("AX Comments", "")
        r["_reviewed"] = status not in REJECT_STATUSES and not comment.lower().startswith("duplicate")
        label = r.get("Issue related", "")
        r["_ocr"] = label in OCR_LABELS
        r["_po"] = label in PO_LABELS
        r["_sc"] = label in SC_LABELS
        r["_acc"] = label == "Accurate Orders"
        r["_cats"] = categorize(comment) if r["_ocr"] else []
        out.append(r)
    return out


def categorize(comment):
    c = comment.lower()
    cats = [name for name, pat in FIELD_CATEGORIES if re.search(pat, c)]
    # "both ship to and company name" shouldn't also count as generic ship-to/company errors
    if "Contact name in Ship To + Company Name" in cats:
        cats = [x for x in cats if x not in ("Ship To / shipping address", "Company name")]
    return cats or ["Other / uncategorized"]


def stats(rows):
    rev = [r for r in rows if r["_reviewed"]]
    n = len(rev)
    acc = sum(r["_acc"] for r in rev)
    ocr = sum(r["_ocr"] for r in rev)
    po = sum(r["_po"] for r in rev)
    sc = sum(r["_sc"] for r in rev)
    return dict(
        n=n, acc=acc, ocr=ocr, po=po, sc=sc,
        unlabeled=n - acc - ocr - po - sc,
        acc_pct=acc / n * 100 if n else 0.0,
        ocr_acc_pct=(1 - ocr / n) * 100 if n else 0.0,
        ocr_rate=ocr / n * 100 if n else 0.0,
        rejected=len(rows) - n,
    )


def arrow(delta, good_up=True, eps=0.5):
    if abs(delta) < eps:
        return "→"
    up = delta > 0
    return ("▲" if up else "▼") + ("" if up == good_up else " ⚠")


def fmt_delta(delta):
    return f"{delta:+.1f} pts"


def cat_counts(rows):
    c = Counter()
    for r in rows:
        if r["_reviewed"] and r["_ocr"]:
            c.update(r["_cats"])
    return c


def by_key(rows, key):
    d = defaultdict(list)
    for r in rows:
        if r.get(key):
            d[r[key]].append(r)
    return d


def md_escape(s):
    return s.replace("|", "\\|").replace("\n", " ")


def render(rows, day):
    days = sorted({r["_date"] for r in rows})
    if day not in days:
        raise SystemExit(f"No rows logged for {day}; latest logged day is {days[-1]}")
    idx = days.index(day)
    last7 = set(days[max(0, idx - 6): idx + 1])
    prev30 = set(days[max(0, idx - 36): max(0, idx - 6)])
    last14 = days[max(0, idx - 13): idx + 1]
    window = [r for r in rows if r["_date"] <= day]

    today_rows = [r for r in window if r["_date"] == day]
    prev_day = days[idx - 1] if idx > 0 else None
    prev_rows = [r for r in window if r["_date"] == prev_day] if prev_day else []
    r7 = [r for r in window if r["_date"] in last7]
    r30 = [r for r in window if r["_date"] in prev30]

    st, sp, s7, s30, sall = (stats(today_rows), stats(prev_rows), stats(r7), stats(r30), stats(window))

    L = []
    L.append(f"# Storm Creek OCR Daily Report — {day:%a %b %d, %Y}")
    L.append("")
    L.append(f"Source: *Live Orders* tab · report day = latest logged day ({day}) · "
             f"history {days[0]} → {day} ({sall['n']:,} reviewed orders, {len(days)} logged days).")
    L.append("")
    L.append("> **OCR accuracy** = orders without an OCR-attributable error (the part we fix). "
             "**Overall accuracy** = orders marked *Accurate Orders* (also excludes PO/client-side issues).")
    L.append("")

    # ---------- Headline ----------
    L.append("## 1. Headline")
    L.append("")
    L.append("| Metric | Report day | Prev day | Last 7 days | Prior 30 days | Day vs prior 30 |")
    L.append("|---|---|---|---|---|---|")
    def row(name, k, good_up=True, pct=True):
        f = (lambda s: f"{s[k]:.1f}%") if pct else (lambda s: f"{s[k]}")
        d = st[k] - s30[k]
        trend = f"{arrow(d, good_up)} {fmt_delta(d)}" if pct else ""
        L.append(f"| {name} | **{f(st)}** | {f(sp) if prev_rows else '–'} | {f(s7)} | "
                 f"{f(s30) if s30['n'] else '–'} | {trend if s30['n'] else '–'} |")
    row("OCR accuracy", "ocr_acc_pct")
    row("Overall accuracy", "acc_pct")
    row("Orders reviewed", "n", pct=False)
    row("OCR errors", "ocr", pct=False)
    row("PO (source) issues", "po", pct=False)
    row("Storm Creek issues", "sc", pct=False)
    L.append("")
    if st["unlabeled"]:
        L.append(f"_Note: {st['unlabeled']} reviewed order(s) today have no *Issue related* label yet — "
                 "they are counted as not accurate in overall accuracy but not as OCR errors._")
        L.append("")

    # ---------- Error categories ----------
    c_today, c7, c30 = cat_counts(today_rows), cat_counts(r7), cat_counts(r30)
    n7_days = max(1, len(last7))
    n30_days = max(1, len(prev30))
    L.append("## 2. OCR error categories (what to fix)")
    L.append("")
    L.append("Categorized from reviewer *AX Comments* on OCR-flagged orders (one order can hit several fields). "
             "Per-day rate compares the last 7 logged days against the prior 30.")
    L.append("")
    L.append("| Field / error type | Report day | Last 7d | Per day (7d) | Per day (prior 30d) | Trend |")
    L.append("|---|---|---|---|---|---|")
    all_cats = set(c7) | set(c_today) | set(c30)
    ranked = sorted(all_cats, key=lambda k: (-c7[k], -c_today[k], -c30[k]))
    for k in ranked:
        pd7, pd30 = c7[k] / n7_days, c30[k] / n30_days
        if c7[k] == 0 and c_today[k] == 0 and pd30 < 0.2:
            continue
        d = pd7 - pd30
        tr = "→" if abs(d) < 0.15 else ("▲ rising" if d > 0 else "▼ falling")
        L.append(f"| {k} | {c_today[k]} | {c7[k]} | {pd7:.2f} | {pd30:.2f} | {tr} |")
    L.append("")

    # ---------- Report-day OCR errors ----------
    today_ocr = [r for r in today_rows if r["_reviewed"] and r["_ocr"]]
    L.append(f"## 3. Report-day OCR errors ({len(today_ocr)}) — action list")
    L.append("")
    if today_ocr:
        L.append("| Account | PO # | Category | Reviewer comment |")
        L.append("|---|---|---|---|")
        for r in sorted(today_ocr, key=lambda r: (r["_cats"][0], r["Distributor"])):
            L.append(f"| {md_escape(r['Distributor'])} | {md_escape(r.get('PO Number', ''))} | "
                     f"{', '.join(r['_cats'])} | {md_escape(r['AX Comments'])[:220]} |")
    else:
        L.append("No OCR errors logged today.")
    L.append("")

    # ---------- Accounts ----------
    L.append("## 4. Account (distributor) trends")
    L.append("")
    d7 = by_key([r for r in r7 if r["_reviewed"]], "Distributor")
    d30 = by_key([r for r in r30 if r["_reviewed"]], "Distributor")
    d14_days = defaultdict(set)
    for r in window:
        if r["_date"] in last14 and r["_reviewed"] and r["_ocr"]:
            d14_days[r["Distributor"]].add(r["_date"])

    repeat = sorted(((dist, ds) for dist, ds in d14_days.items() if len(ds) >= 2),
                    key=lambda x: (-len(x[1]), x[0]))
    L.append("### 4a. Repeat offenders — OCR errors on 2+ separate days in the last 14 logged days")
    L.append("")
    if repeat:
        L.append("| Account | Days with OCR errors | OCR errors (14d) | Most common field errors (14d) |")
        L.append("|---|---|---|---|")
        for dist, ds in repeat[:15]:
            rs = [r for r in window if r["Distributor"] == dist and r["_date"] in last14
                  and r["_reviewed"] and r["_ocr"]]
            cc = Counter(c for r in rs for c in r["_cats"]).most_common(3)
            L.append(f"| {md_escape(dist)} | {len(ds)} | {len(rs)} | "
                     f"{', '.join(f'{k} ({v})' for k, v in cc)} |")
    else:
        L.append("None.")
    L.append("")

    L.append("### 4b. Worst OCR accuracy, last 7 logged days (accounts with 5+ orders)")
    L.append("")
    worst = []
    for dist, rs in d7.items():
        s = stats(rs)
        if s["n"] >= 5 and s["ocr"]:
            prior = stats(d30.get(dist, [])) if dist in d30 else None
            worst.append((s["ocr_acc_pct"], -s["ocr"], dist, s, prior))
    worst.sort()
    if worst:
        L.append("| Account | Orders (7d) | OCR errors | OCR accuracy (7d) | Prior 30d | Change |")
        L.append("|---|---|---|---|---|---|")
        for _, _, dist, s, p in worst[:12]:
            if p and p["n"]:
                ch = s["ocr_acc_pct"] - p["ocr_acc_pct"]
                pcol, chcol = f"{p['ocr_acc_pct']:.1f}% ({p['n']})", f"{arrow(ch)} {fmt_delta(ch)}"
            else:
                pcol, chcol = "new", "–"
            L.append(f"| {md_escape(dist)} | {s['n']} | {s['ocr']} | {s['ocr_acc_pct']:.1f}% | {pcol} | {chcol} |")
    else:
        L.append("No account with 5+ orders had OCR errors in the last 7 days.")
    L.append("")

    L.append("### 4c. Improved accounts (were a problem in prior 30d, clean or better in last 7d)")
    L.append("")
    improved = []
    for dist, rs in d30.items():
        p = stats(rs)
        if p["ocr"] >= 3 and dist in d7:
            s = stats(d7[dist])
            if s["n"] >= 3 and s["ocr_acc_pct"] - p["ocr_acc_pct"] >= 5:
                improved.append((s["ocr_acc_pct"] - p["ocr_acc_pct"], dist, s, p))
    improved.sort(reverse=True)
    if improved:
        L.append("| Account | Prior 30d OCR acc. | Last 7d OCR acc. | Change |")
        L.append("|---|---|---|---|")
        for ch, dist, s, p in improved[:8]:
            L.append(f"| {md_escape(dist)} | {p['ocr_acc_pct']:.1f}% ({p['ocr']}/{p['n']} err) | "
                     f"{s['ocr_acc_pct']:.1f}% ({s['ocr']}/{s['n']} err) | ▲ {fmt_delta(ch)} |")
    else:
        L.append("None this period.")
    L.append("")

    # ---------- Daily trend ----------
    L.append("## 5. Daily trend (last 14 logged days)")
    L.append("")
    L.append("| Date | Orders | OCR errors | OCR accuracy | Overall accuracy | PO issues | Top OCR field |")
    L.append("|---|---|---|---|---|---|---|")
    for d in last14:
        rs = [r for r in window if r["_date"] == d]
        s = stats(rs)
        top = cat_counts(rs).most_common(1)
        L.append(f"| {d:%a %m/%d} | {s['n']} | {s['ocr']} | {s['ocr_acc_pct']:.1f}% | "
                 f"{s['acc_pct']:.1f}% | {s['po']} | {top[0][0] if top else '–'} |")
    L.append("")

    # ---------- Weekly trend ----------
    L.append("## 6. Weekly trend")
    L.append("")
    L.append("| Week starting | Orders | OCR errors | OCR accuracy | Overall accuracy |")
    L.append("|---|---|---|---|---|")
    weeks = defaultdict(list)
    for r in window:
        weeks[r["_date"] - datetime.timedelta(days=r["_date"].weekday())].append(r)
    for wk in sorted(weeks)[-10:]:
        s = stats(weeks[wk])
        L.append(f"| {wk:%b %d} | {s['n']} | {s['ocr']} | {s['ocr_acc_pct']:.1f}% | {s['acc_pct']:.1f}% |")
    L.append("")

    # ---------- Associates ----------
    L.append("## 7. Reviewer volume (last 7 logged days)")
    L.append("")
    L.append("Flag rate = share of their orders they marked as OCR errors — large gaps between "
             "reviewers can mean inconsistent labeling rather than OCR quality.")
    L.append("")
    L.append("| Processed By | Orders | OCR flagged | Flag rate |")
    L.append("|---|---|---|---|")
    for who, rs in sorted(by_key([r for r in r7 if r["_reviewed"]], "Processed By").items(),
                          key=lambda x: -len(x[1])):
        s = stats(rs)
        L.append(f"| {md_escape(who)} | {s['n']} | {s['ocr']} | {s['ocr_rate']:.1f}% |")
    L.append("")

    # ---------- Where to improve ----------
    L.append("## 8. Where improvement is needed")
    L.append("")
    recs = []
    for k in ranked[:4]:
        if c7[k]:
            share = c7[k] / max(1, s7["ocr"]) * 100
            recs.append(f"**{k}** — {c7[k]} hits in the last 7 days (~{share:.0f}% of OCR errors), "
                        f"{c30[k] / n30_days:.2f}/day before vs {c7[k] / n7_days:.2f}/day now.")
    if repeat:
        recs.append("**Account-specific tuning** for repeat offenders: " +
                    ", ".join(f"{d} ({len(ds)} days)" for d, ds in repeat[:5]) + ".")
    gap = s7["ocr_acc_pct"] - s30["ocr_acc_pct"] if s30["n"] else 0
    recs.append(f"7-day OCR accuracy is {s7['ocr_acc_pct']:.1f}% vs {s30['ocr_acc_pct']:.1f}% in the prior 30 days "
                f"({arrow(gap)} {fmt_delta(gap)}).")
    for i, t in enumerate(recs, 1):
        L.append(f"{i}. {t}")
    L.append("")

    summary = dict(day=day, today=st, prev=sp, last7=s7, prior30=s30,
                   top_cats=[k for k in ranked[:3] if c7[k]],
                   repeat=[d for d, _ in repeat[:3]], today_ocr=len(today_ocr))
    return "\n".join(L), summary


def main():
    args = sys.argv[1:]
    day = None
    if "--day" in args:
        i = args.index("--day")
        day = parse_date(args[i + 1])
        del args[i:i + 2]
    if len(args) != 2:
        print(__doc__)
        sys.exit(1)
    rows = load_rows(args[0])
    if day is None:
        day = max(r["_date"] for r in rows)
    report, s = render(rows, day)
    with open(args[1], "w", encoding="utf-8") as f:
        f.write(report + "\n")
    t, p = s["today"], s["prior30"]
    print(f"Wrote {args[1]}")
    print(f"SUMMARY day={s['day']} ocr_acc={t['ocr_acc_pct']:.1f}% overall={t['acc_pct']:.1f}% "
          f"orders={t['n']} ocr_err={t['ocr']} po={t['po']} | 7d_ocr_acc={s['last7']['ocr_acc_pct']:.1f}% "
          f"prior30_ocr_acc={p['ocr_acc_pct']:.1f}% | top={s['top_cats']} | repeat={s['repeat']}")


if __name__ == "__main__":
    main()
