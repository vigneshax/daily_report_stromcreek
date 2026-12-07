#!/usr/bin/env python3
"""
Storm Creek daily OCR accuracy report.

Reads a CSV export of the "Live Orders" tab of the tracker spreadsheet
https://docs.google.com/spreadsheets/d/1SGFQmGZ59tKD4tdWKG3o1acZsZtZM85kN3sbUKUSGH4
and writes a Markdown report focused on the most recent logged day, with
category and account trends over the preceding days.

Usage:
    python3 generate_report.py <live_orders.csv> <output_report.md> [YYYY-MM-DD]

The optional date picks the report day; default is the latest date in the sheet.

Required columns: Date, Week#, Processed By, Order Status, PO Number,
Distributor, AX Comments, Issue related.  Optional (used when present):
Secondary Cat for OCR Issue, Distributor wise, Dev Notes, Status.
"""
import csv
import re
import sys
import datetime
from collections import Counter, defaultdict

ACCURATE = "Accurate Orders"
OCR_LABELS = ("OCR Issue", "OCR / Email Format")      # attributable to our extraction
EXTERNAL_LABELS = ("PO Issue", "Storm Creek Issue")   # problem on the PO / client side
FLAGGED = OCR_LABELS + EXTERNAL_LABELS

# Error taxonomy applied to AX Comments (a comment can hit several categories).
# Order matters only for display.
CATEGORIES = [
    ("Ship-to / address", r"ship ?to|shipping address|ship address|secondline|second line|"
                          r"distributor address|reference number.*address|address"),
    ("Split / drop ship", r"split ?ship|drop ?ship"),
    ("Ship method / carrier", r"ship(ping)? method|carrier|\bups\b|fedex|ground|shipper"),
    ("Account number", r"account (number|no|numbe|id)|acct|shipping account"),
    ("RG / STC / AIM", r"\bstc\b|state to credit|reporting group|\brg\b|\baim\b|facilis"),
    ("Order type", r"order type"),
    ("Product color", r"colou?r|\bjet\b|\bblk\b|charcoal|\bnavy\b|\bgr[ae]y\b"),
    ("Product size", r"\bsizes?\b|\b(xs|s|m|l|xl|2xl|3xl|4xl|lt|xlt)\b size"),
    ("Part ID / line / SKU", r"part ?id|product ?id|product code|\bsku\b|line record|\bitem\b.*not captured|"
                             r"system captures? \w+s?\b|line/part|\blines?\b.*not captured|new lines|"
                             r"product (was )?captured wrong|\d{4}s? product"),
    ("Quantity", r"\bqty\b|quantity"),
    ("PO total / price", r"po total|price|pricing"),
    ("PO number", r"po ?(number|no\b|#)"),
    ("PO contact / email", r"po contact|po mail|contact email|email"),
    ("Company name", r"company name"),
    ("Decoration / proof / logo", r"proof|logo|imprint|embroider|decoration|\bff\b"),
    ("Extra / unnecessary text captured", r"unnecessary|extra .*captured"),
    ("PSST / special program", r"\bpsst\b"),
    ("Not available in PPC", r"not available in ppc|unavailable in ppc|ppc"),
]
CATEGORY_RE = [(n, re.compile(p, re.IGNORECASE)) for n, p in CATEGORIES]

# Map the reviewers' "Secondary Cat for OCR Issue" values to the taxonomy above.
SECONDARY_MAP = {
    "product color": "Product color", "product size": "Product size",
    "account number": "Account number", "account numbe (not listed)": "Account number",
    "shipping account": "Account number",
    "line/part id issue": "Part ID / line / SKU", "line / part id issue": "Part ID / line / SKU",
    "product code": "Part ID / line / SKU", "product type": "Part ID / line / SKU",
    "shipping method": "Ship method / carrier", "shipper number": "Ship method / carrier",
    "rg/stc": "RG / STC / AIM", "rg & stc": "RG / STC / AIM",
    "shipping details": "Ship-to / address", "shipping address": "Ship-to / address",
    "dropship address": "Split / drop ship", "split ship address": "Split / drop ship",
    "split ship": "Split / drop ship",
    "order type": "Order type", "po total": "PO total / price", "price": "PO total / price",
    "po number": "PO number", "quantity": "Quantity", "qty": "Quantity",
    "product proof": "Decoration / proof / logo", "po contact": "PO contact / email",
    "product unavailable in ppc": "Not available in PPC", "not available in ppc": "Not available in PPC",
}


def parse_date(s):
    m, d, y = s.strip().split("/")
    return datetime.date(int(y), int(m), int(d))


def load_rows(csv_path):
    rows = []
    with open(csv_path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            r = {(k or "").strip(): (v or "").strip() for k, v in r.items()}
            if not r.get("Date"):
                continue
            try:
                r["_date"] = parse_date(r["Date"])
            except ValueError:
                continue
            r["_dist"] = re.sub(r"\s+", " ", r.get("Distributor", "")).strip()
            rows.append(r)
    return rows


def categorize(r):
    cats = set()
    sec = r.get("Secondary Cat for OCR Issue", "").strip().lower()
    if sec in SECONDARY_MAP:
        cats.add(SECONDARY_MAP[sec])
    text = r.get("AX Comments", "")
    for name, rx in CATEGORY_RE:
        if rx.search(text):
            cats.add(name)
    return cats or {"Other / uncategorized"}


def is_missing_on_po(r):
    """Comment says the info was absent on the PO (so not an extraction miss)."""
    return bool(re.search(r"not (provided|mentioned|given|listed)|didn'?t mention|was not on po|"
                          r"no ship ?to|not available in ppc", r.get("AX Comments", ""), re.I))


def stats(recs):
    reviewed = [r for r in recs if r.get("Issue related")]
    n = len(reviewed)
    acc = sum(1 for r in reviewed if r["Issue related"] == ACCURATE)
    ocr = sum(1 for r in reviewed if r["Issue related"] in OCR_LABELS)
    ext = sum(1 for r in reviewed if r["Issue related"] in EXTERNAL_LABELS)
    return dict(logged=len(recs), reviewed=n, accurate=acc, ocr=ocr, ext=ext,
                unreviewed=len(recs) - n,
                acc_pct=acc / n * 100 if n else 0.0,
                ocr_acc_pct=(n - ocr) / n * 100 if n else 0.0)


def pct(a, b):
    return a / b * 100 if b else 0.0


def arrow(delta, good_when_up=True, eps=1.0):
    if abs(delta) < eps:
        return "→"
    up = delta > 0
    return ("▲" if up else "▼") + (" ✅" if up == good_when_up else " ⚠️")


def render(rows, report_day):
    dates = sorted({r["_date"] for r in rows if r["_date"] <= report_day})
    if report_day not in dates:
        raise SystemExit(f"No rows for {report_day}; latest is {dates[-1]}")
    i = dates.index(report_day)
    prev_day = dates[i - 1] if i > 0 else None
    last5 = dates[max(0, i - 4): i + 1]
    prior5 = dates[max(0, i - 9): max(0, i - 4)]
    last10 = dates[max(0, i - 9): i + 1]
    prior10 = dates[max(0, i - 19): max(0, i - 9)]
    last20 = dates[max(0, i - 19): i + 1]

    by_day = defaultdict(list)
    for r in rows:
        by_day[r["_date"]].append(r)

    def recs(ds):
        return [r for d in ds for r in by_day[d]]

    today = by_day[report_day]
    t = stats(today)
    p = stats(by_day[prev_day]) if prev_day else None
    s5, s20 = stats(recs(last5)), stats(recs(last20))
    s_all = stats(rows)

    L = []
    w = L.append
    w(f"# Storm Creek OCR Daily Report — {report_day:%a %d %b %Y}")
    w("")
    w(f"Source: *Live Orders* tab, {len(rows):,} logged orders from {dates[0]} to {dates[-1]}. "
      f"Run date {datetime.date.today()}. Report day = latest logged day ({report_day}); comparisons use logged working days.")
    w("")
    w("**How to read the two accuracy numbers:** *Order accuracy* = orders marked "
      "\"Accurate Orders\" ÷ reviewed orders. *OCR accuracy* only counts errors our "
      "extraction owns (OCR Issue, OCR / Email Format); PO Issue and Storm Creek Issue "
      "rows are the PO/client's problem and are excluded from the OCR miss count.")
    w("")

    # ---------------- Headline ----------------
    w("## 1. Headline")
    w("")
    w("| Metric | Report day | Prev day | Last 5 days | Last 20 days | All-time |")
    w("|---|---|---|---|---|---|")
    pv = lambda s, k: f"{s[k]:.1f}%" if s else "–"
    w(f"| Order accuracy | **{t['acc_pct']:.1f}%** | {pv(p,'acc_pct')} | {s5['acc_pct']:.1f}% | "
      f"{s20['acc_pct']:.1f}% | {s_all['acc_pct']:.1f}% |")
    w(f"| OCR accuracy | **{t['ocr_acc_pct']:.1f}%** | {pv(p,'ocr_acc_pct')} | {s5['ocr_acc_pct']:.1f}% | "
      f"{s20['ocr_acc_pct']:.1f}% | {s_all['ocr_acc_pct']:.1f}% |")
    w(f"| Orders reviewed | {t['reviewed']} | {p['reviewed'] if p else '–'} | {s5['reviewed']} | "
      f"{s20['reviewed']} | {s_all['reviewed']:,} |")
    w(f"| OCR issues | {t['ocr']} | {p['ocr'] if p else '–'} | {s5['ocr']} | {s20['ocr']} | {s_all['ocr']:,} |")
    w(f"| PO / client issues | {t['ext']} | {p['ext'] if p else '–'} | {s5['ext']} | {s20['ext']} | {s_all['ext']:,} |")
    w(f"| Logged but not yet classified | {t['unreviewed']} | {p['unreviewed'] if p else '–'} | "
      f"{s5['unreviewed']} | {s20['unreviewed']} | {s_all['unreviewed']:,} |")
    w("")
    d20 = t["ocr_acc_pct"] - s20["ocr_acc_pct"]
    w(f"- OCR accuracy on {report_day} is **{abs(d20):.1f} pts {'above' if d20 >= 0 else 'below'}** "
      f"the 20-day average {arrow(d20)}.")
    s5p = stats(recs(prior5))
    if prior5:
        d5 = s5["ocr_acc_pct"] - s5p["ocr_acc_pct"]
        w(f"- Last 5 days vs the 5 before: OCR accuracy {s5p['ocr_acc_pct']:.1f}% → "
          f"{s5['ocr_acc_pct']:.1f}% ({d5:+.1f} pts) {arrow(d5)}.")
    w("")

    # ---------------- Today's issues ----------------
    w(f"## 2. Every flagged order on {report_day} (your fix list)")
    w("")
    flagged_today = [r for r in today if r.get("Issue related") in FLAGGED]
    if not flagged_today:
        w("_No flagged orders._")
    else:
        w("| # | Label | Category | Distributor | PO | Reviewer comment |")
        w("|---|---|---|---|---|---|")
        flagged_today.sort(key=lambda r: (r["Issue related"] not in OCR_LABELS, r["_dist"]))
        for n, r in enumerate(flagged_today, 1):
            cats = ", ".join(sorted(categorize(r)))
            note = " *(info missing on PO)*" if r["Issue related"] in OCR_LABELS and is_missing_on_po(r) else ""
            cm = r.get("AX Comments", "").replace("|", "/").replace("\n", " ")
            w(f"| {n} | {r['Issue related']} | {cats} | {r['_dist']} | {r.get('PO Number','')} | {cm}{note} |")
    unrev = [r for r in today if not r.get("Issue related")]
    if unrev:
        w("")
        w(f"Logged but not classified ({len(unrev)}): " + "; ".join(
            f"{r['_dist']} — {r.get('AX Comments') or '(no comment)'}" for r in unrev))
    w("")

    # ---------------- Category trends ----------------
    w("## 3. OCR error categories — trend")
    w("")
    w("Counts of **OCR-attributable** flagged orders by category (an order can hit several). "
      "Rate = per 100 reviewed orders, so busy days don't distort the comparison.")
    w("")

    def cat_counts(ds):
        c = Counter()
        for r in recs(ds):
            if r.get("Issue related") in OCR_LABELS:
                c.update(categorize(r))
        return c
    ct, c5, cp5, c20 = cat_counts([report_day]), cat_counts(last5), cat_counts(prior5), cat_counts(last20)
    sp5 = stats(recs(prior5))
    names = sorted(set(c20) | set(ct), key=lambda k: -c20[k])
    w("| Category | Report day | Last 5d | Prior 5d | Rate last 5d | Rate prior 5d | Trend | Last 20d |")
    w("|---|---|---|---|---|---|---|---|")
    rising, falling = [], []
    for k in names:
        r5 = pct(c5[k], s5["reviewed"])
        rp = pct(cp5[k], sp5["reviewed"])
        delta = r5 - rp
        tr = arrow(delta, good_when_up=False, eps=0.3)
        if delta >= 0.3 and c5[k] >= 3:
            rising.append((k, c5[k], cp5[k]))
        if delta <= -0.3 and cp5[k] >= 3:
            falling.append((k, c5[k], cp5[k]))
        w(f"| {k} | {ct[k]} | {c5[k]} | {cp5[k]} | {r5:.2f} | {rp:.2f} | {tr} | {c20[k]} |")
    w("")

    # PO / client side issues
    ext_c = Counter()
    for r in recs(last20):
        if r.get("Issue related") in EXTERNAL_LABELS:
            ext_c.update(categorize(r))
    if ext_c:
        w("PO / client-side issues in the last 20 days (not OCR misses, but worth a rule or "
          "a note back to the distributor): " +
          ", ".join(f"{k} ({v})" for k, v in ext_c.most_common(8)) + ".")
        w("")

    # ---------------- Daily & weekly trend ----------------
    w("## 4. Accuracy trend")
    w("")
    w("### Last 15 logged days")
    w("")
    w("| Date | Reviewed | Order acc. | OCR acc. | OCR issues | PO/client issues | Unclassified |")
    w("|---|---|---|---|---|---|---|")
    for d in dates[max(0, i - 14): i + 1]:
        s = stats(by_day[d])
        bold = "**" if d == report_day else ""
        w(f"| {bold}{d:%a %m-%d}{bold} | {s['reviewed']} | {s['acc_pct']:.1f}% | {s['ocr_acc_pct']:.1f}% | "
          f"{s['ocr']} | {s['ext']} | {s['unreviewed']} |")
    w("")
    w("### By week")
    w("")
    w("| Week starting | Reviewed | Order acc. | OCR acc. | OCR issues |")
    w("|---|---|---|---|---|")
    by_week = defaultdict(list)
    for r in rows:
        if r["_date"] <= report_day:
            by_week[r["_date"] - datetime.timedelta(days=r["_date"].weekday())].append(r)
    for wk in sorted(by_week):
        s = stats(by_week[wk])
        w(f"| {wk} | {s['reviewed']} | {s['acc_pct']:.1f}% | {s['ocr_acc_pct']:.1f}% | {s['ocr']} |")
    w("")

    # ---------------- Accounts ----------------
    w("## 5. Accounts (distributors) — trend")
    w("")

    def dist_stats(ds):
        g = defaultdict(list)
        for r in recs(ds):
            if r["_dist"]:
                g[r["_dist"]].append(r)
        return {k: stats(v) for k, v in g.items()}
    dl, dp = dist_stats(last10), dist_stats(prior10)
    w(f"### Worst OCR accuracy, last 10 logged days ({last10[0]} → {last10[-1]}, min 8 orders)")
    w("")
    w("| Distributor | Orders | OCR issues | OCR acc. | Prior 10d OCR acc. | Change |")
    w("|---|---|---|---|---|---|")
    worst = sorted([(k, v) for k, v in dl.items() if v["reviewed"] >= 8 and v["ocr"] > 0],
                   key=lambda kv: (kv[1]["ocr_acc_pct"], -kv[1]["reviewed"]))[:12]
    for k, v in worst:
        pr = dp.get(k)
        if pr and pr["reviewed"] >= 3:
            ch = v["ocr_acc_pct"] - pr["ocr_acc_pct"]
            w(f"| {k} | {v['reviewed']} | {v['ocr']} | {v['ocr_acc_pct']:.1f}% | {pr['ocr_acc_pct']:.1f}% | "
              f"{ch:+.1f} {arrow(ch)} |")
        else:
            w(f"| {k} | {v['reviewed']} | {v['ocr']} | {v['ocr_acc_pct']:.1f}% | – | new / low volume |")
    w("")

    # repeat offenders: OCR issues on >=3 distinct days in last 10
    days_hit = defaultdict(set)
    cats_hit = defaultdict(Counter)
    for r in recs(last10):
        if r.get("Issue related") in OCR_LABELS and r["_dist"]:
            days_hit[r["_dist"]].add(r["_date"])
            cats_hit[r["_dist"]].update(categorize(r))
    repeat = sorted([(k, len(v)) for k, v in days_hit.items() if len(v) >= 3], key=lambda x: -x[1])
    w("### Repeat offenders (OCR issues on 3+ of the last 10 logged days)")
    w("")
    if repeat:
        w("These are the best candidates for a distributor-specific template / prompt fix.")
        w("")
        w("| Distributor | Days with OCR issues | Main categories |")
        w("|---|---|---|")
        for k, n in repeat[:12]:
            w(f"| {k} | {n} | " + ", ".join(f"{c} ({x})" for c, x in cats_hit[k].most_common(3)) + " |")
    else:
        w("_None._")
    w("")

    # biggest movers
    movers = []
    for k, v in dl.items():
        pr = dp.get(k)
        if pr and v["reviewed"] >= 8 and pr["reviewed"] >= 8:
            movers.append((v["ocr_acc_pct"] - pr["ocr_acc_pct"], k, pr, v))
    movers.sort()
    w("### Biggest movers vs the prior 10 days (8+ orders in both windows)")
    w("")
    w("| Distributor | Prior OCR acc. | Last 10d OCR acc. | Change |")
    w("|---|---|---|---|")
    pick = [m for m in movers[:5] if m[0] < 0] + [m for m in movers[::-1][:5] if m[0] > 0]
    for ch, k, pr, v in pick:
        w(f"| {k} | {pr['ocr_acc_pct']:.1f}% ({pr['reviewed']}) | {v['ocr_acc_pct']:.1f}% ({v['reviewed']}) | "
          f"{ch:+.1f} {arrow(ch)} |")
    w("")

    # ---------------- Where to improve ----------------
    w("## 6. Where improvement is needed (auto-generated)")
    w("")
    top20 = [(k, v) for k, v in c20.most_common(4)]
    total_ocr20 = s20["ocr"] or 1
    w(f"1. **Top OCR error categories (last 20 days):** " + "; ".join(
        f"{k} — {v} orders ({v/total_ocr20*100:.0f}% of OCR issues)" for k, v in top20) + ".")
    if rising:
        w("2. **Getting worse (last 5 vs prior 5 days):** " + "; ".join(
            f"{k} ({b} → {a})" for k, a, b in rising) + ".")
    else:
        w("2. **Getting worse:** no category rose meaningfully in the last 5 days.")
    if falling:
        w("3. **Improving:** " + "; ".join(f"{k} ({b} → {a})" for k, a, b in falling) + ".")
    else:
        w("3. **Improving:** no category fell meaningfully in the last 5 days.")
    if repeat:
        w("4. **Accounts to target:** " + ", ".join(f"{k} ({n} days)" for k, n in repeat[:5]) + ".")
    miss_po = sum(1 for r in recs(last20) if r.get("Issue related") in OCR_LABELS and is_missing_on_po(r))
    if miss_po:
        w(f"5. **Labelling check:** {miss_po} orders in the last 20 days are tagged *OCR Issue* but the "
          "comment says the info wasn't on the PO (e.g. ship-to missing → distributor address used). "
          "If these are really PO issues, OCR accuracy is understated; if the expected behaviour is a "
          "fallback rule, it's a logic fix rather than an extraction fix.")
    sec_fill = sum(1 for r in recs(last20) if r.get("Issue related") in OCR_LABELS
                   and r.get("Secondary Cat for OCR Issue", "").lower() not in ("", "accurate orders"))
    w(f"6. **Data hygiene:** {sec_fill} of {s20['ocr']} OCR issues in the last 20 days have a "
      f"*Secondary Cat* filled in; {s20['unreviewed']} logged orders have no *Issue related* label. "
      "Categories above are derived from the reviewer comments where the secondary category is blank.")
    w("")
    return "\n".join(L)


def main():
    if len(sys.argv) not in (3, 4):
        print(__doc__)
        sys.exit(1)
    rows = load_rows(sys.argv[1])
    day = (datetime.date.fromisoformat(sys.argv[3]) if len(sys.argv) == 4
           else max(r["_date"] for r in rows))
    with open(sys.argv[2], "w", encoding="utf-8") as f:
        f.write(render(rows, day) + "\n")
    print(f"Wrote report for {day} to {sys.argv[2]}")


if __name__ == "__main__":
    main()
