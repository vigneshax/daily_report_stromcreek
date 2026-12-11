#!/usr/bin/env python3
"""
Storm Creek daily OCR accuracy report.

Reads a CSV export of the "Live Orders" tab of the tracker spreadsheet
https://docs.google.com/spreadsheets/d/1SGFQmGZ59tKD4tdWKG3o1acZsZtZM85kN3sbUKUSGH4
and writes a Markdown report focused on one day (default: the latest date in
the sheet that has reviewed orders), with trend context across days, error
categories and account (distributor) trends.

Usage:
    python3 generate_report.py <live_orders.csv> <output_report.md> [YYYY-MM-DD]

Columns used (others are ignored): Date, Processed By, Message ID, Order Status,
PO Number, Distributor, AX Comments, Issue related, Secondary Cat for OCR Issue.
"""
import csv
import datetime
import re
import sys
from collections import Counter, defaultdict

ACCURATE = "Accurate Orders"
OCR_CLASSES = ("OCR Issue", "OCR / Email Format")      # fixable on our side
EXTERNAL_CLASSES = ("PO Issue", "Storm Creek Issue")   # customer PO / client data
REVIEW_CLASSES = (ACCURATE,) + OCR_CLASSES + EXTERNAL_CLASSES

# Field-level error categories. Matched against the reviewer comment
# (multi-label: one order can hit several), with the "Secondary Cat" column
# used as a fallback when the comment matches nothing.
CATEGORIES = [
    ("Reporting Group / STC", r"\bSTC\b|state to credit|reporting group|\bRG\b|\bAIM\b|facilis|\bASB\b"),
    ("Account number / Shipping acct", r"account (number|numbe|id)|acc(oun)?t ?(no|#)|shipping account|shipper number|acct"),
    ("Part ID / Product code / Line", r"part ?id|product id|product code|\bsku\b|new line|line was not|captures \w+|wrong product|item (code|number)"),
    ("Product color", r"\bcolou?r\b"),
    ("Product size", r"\bsize\b|\b[2-5]?XL[T]?\b"),
    ("Ship method / Carrier", r"ship(ping)? method|carrier|\bups\b|fedex|usps|ground"),
    ("Ship-to / Address", r"ship ?to|address|drop ?ship|split ship|pickup|second ?line"),
    ("Order type / PSST", r"order type|psst|sample"),
    ("PO number", r"po (number|no|#)|po#"),
    ("PO total / Price / Qty", r"po total|price|\bqty\b|quantity"),
    ("PO contact / Email", r"po contact|contact email|po mail|email"),
    ("Company name", r"company name"),
    ("Terms / In-hands date", r"\bterms\b|in.?hands|ship date|due date"),
]
SECONDARY_MAP = [
    (r"rg|stc", "Reporting Group / STC"),
    (r"account|shipper", "Account number / Shipping acct"),
    (r"line|part|product code|product type", "Part ID / Product code / Line"),
    (r"colou?r", "Product color"),
    (r"size", "Product size"),
    (r"ship(ping)? method", "Ship method / Carrier"),
    (r"address|shipping details|split ship|dropship", "Ship-to / Address"),
    (r"order type|psst", "Order type / PSST"),
    (r"po number", "PO number"),
    (r"total|price|qty|quantity", "PO total / Price / Qty"),
    (r"contact", "PO contact / Email"),
]


def parse_date(s):
    m, d, y = s.strip().split("/")
    return datetime.date(int(y), int(m), int(d))


def categorize(row):
    text = row["AX Comments"]
    # Drop "All Ok - flagged for X which is correct" style clauses: those are
    # false flags, not errors.
    text = re.sub(r"all ?ok[^.\n]*(flag|which is (already )?correct)[^.\n]*", " ", text, flags=re.I)
    cats = [name for name, pat in CATEGORIES if re.search(pat, text, re.I)]
    if not cats:
        sec = row.get("Secondary Cat for OCR Issue", "").strip().lower()
        for pat, name in SECONDARY_MAP:
            if sec and re.search(pat, sec):
                cats = [name]
                break
    return cats or ["Other / unspecified"]


def load_rows(path):
    rows = []
    for r in csv.DictReader(open(path, newline="", encoding="utf-8")):
        if not r.get("Date", "").strip():
            continue
        # Placeholder rows: date pre-filled, nothing else entered yet.
        if not (r.get("Message ID", "").strip() or r.get("Processed By", "").strip()
                or r.get("Distributor", "").strip()):
            continue
        try:
            r["_date"] = parse_date(r["Date"])
        except ValueError:
            continue
        r["_cls"] = r.get("Issue related", "").strip()
        r["_status"] = r.get("Order Status", "").strip().lower()
        r["_dist"] = r.get("Distributor", "").strip().rstrip(",") or "(blank)"
        r["_cats"] = categorize(r) if r["_cls"] in OCR_CLASSES + EXTERNAL_CLASSES else []
        rows.append(r)
    return rows


def stats(rows):
    rev = [r for r in rows if r["_cls"] in REVIEW_CLASSES]
    n = len(rev)
    acc = sum(r["_cls"] == ACCURATE for r in rev)
    ocr = sum(r["_cls"] in OCR_CLASSES for r in rev)
    po = sum(r["_cls"] == "PO Issue" for r in rev)
    sc = sum(r["_cls"] == "Storm Creek Issue" for r in rev)
    return dict(
        n=n, acc=acc, ocr=ocr, po=po, sc=sc,
        acc_pct=acc / n * 100 if n else 0.0,
        # OCR accuracy = share of reviewed orders with no OCR-attributable error.
        ocr_pct=(n - ocr) / n * 100 if n else 0.0,
        rejected=sum("reject" in r["_status"] for r in rows),
        unclassified=sum(r["_cls"] not in REVIEW_CLASSES and "reject" not in r["_status"] for r in rows),
        total=len(rows),
    )


def pct(x):
    return f"{x:.1f}%"


def delta(a, b):
    d = a - b
    arrow = "▲" if d > 0.05 else ("▼" if d < -0.05 else "▬")
    return f"{arrow} {d:+.1f} pts"


def week_start(d):
    return d - datetime.timedelta(days=d.weekday())


def render(rows, target):
    by_day = defaultdict(list)
    for r in rows:
        by_day[r["_date"]].append(r)
    days = sorted(d for d in by_day if d <= target)
    if target not in by_day:
        raise SystemExit(f"No rows for {target}")
    prior = [d for d in days if d < target]
    prev_day = prior[-1] if prior else None
    last5 = prior[-5:]
    last20 = prior[-20:]
    win20 = last20 + [target]          # 21 working days incl. today
    win10 = (prior[-9:] + [target])

    def rows_on(ds):
        s = set(ds)
        return [r for r in rows if r["_date"] in s]

    t = stats(by_day[target])
    p = stats(by_day[prev_day]) if prev_day else None
    s5 = stats(rows_on(last5))
    s20 = stats(rows_on(last20))
    month_rows = [r for r in rows if r["_date"].year == target.year and r["_date"].month == target.month and r["_date"] <= target]
    sm = stats(month_rows)
    all_s = stats([r for r in rows if r["_date"] <= target])

    L = []
    w = L.append
    w(f"# Storm Creek OCR Daily Report — {target.isoformat()} ({target.strftime('%A')})")
    w("")
    w(f"Source: *Live Orders* tab, {all_s['total']:,} logged orders from {days[0]} to {target}. "
      "Accuracy = Accurate Orders ÷ reviewed orders. **OCR accuracy** counts only OCR-attributable "
      "errors (`OCR Issue`, `OCR / Email Format`) — the part we can fix; `PO Issue` and "
      "`Storm Creek Issue` are customer/client-side.")
    w("")

    # ---------------- Headline ----------------
    w("## 1. Headline")
    w("")
    w("| Metric | Today | Prev day | Last 5 days | Last 20 days | Month-to-date |")
    w("|---|---|---|---|---|---|")
    def row(label, key, fmt=pct):
        vals = [t, p, s5, s20, sm]
        w(f"| {label} | " + " | ".join(fmt(v[key]) if v else "—" for v in vals) + " |")
    row("Reviewed orders", "n", lambda x: f"{x:,}")
    row("Overall accuracy", "acc_pct")
    row("**OCR accuracy**", "ocr_pct")
    row("OCR errors", "ocr", str)
    row("PO issues (customer)", "po", str)
    row("Storm Creek issues", "sc", str)
    w("")
    w(f"- Overall accuracy today **{pct(t['acc_pct'])}** — {delta(t['acc_pct'], s20['acc_pct'])} vs 20-day avg"
      + (f", {delta(t['acc_pct'], p['acc_pct'])} vs {prev_day}" if p else "") + ".")
    w(f"- OCR accuracy today **{pct(t['ocr_pct'])}** — {delta(t['ocr_pct'], s20['ocr_pct'])} vs 20-day avg "
      f"({t['ocr']} OCR errors on {t['n']} reviewed orders).")
    ext = t["po"] + t["sc"]
    errs = t["ocr"] + ext
    if errs:
        w(f"- Of today's {errs} flagged orders, **{t['ocr']} ({t['ocr']/errs*100:.0f}%) are OCR-side** and "
          f"{ext} are PO/client-side.")
    if t["rejected"] or t["unclassified"]:
        w(f"- Not counted in accuracy: {t['rejected']} file-rejected, {t['unclassified']} not yet classified.")
    w("")

    # ---------------- Today's errors ----------------
    today_err = [r for r in by_day[target] if r["_cls"] in OCR_CLASSES + EXTERNAL_CLASSES]
    w("## 2. Today's errors by category")
    w("")
    cat_ocr, cat_ext = Counter(), Counter()
    for r in today_err:
        for c in r["_cats"]:
            (cat_ocr if r["_cls"] in OCR_CLASSES else cat_ext)[c] += 1
    win_ocr = Counter(c for r in rows_on(last20) if r["_cls"] in OCR_CLASSES for c in r["_cats"])
    w("| Category | OCR errors today | 20-day daily avg | PO/client issues today |")
    w("|---|---|---|---|")
    for c in sorted(set(cat_ocr) | set(cat_ext), key=lambda c: (-cat_ocr[c], -cat_ext[c])):
        avg = win_ocr[c] / max(len(last20), 1)
        flag = " ⚠️" if cat_ocr[c] >= max(2, 2 * avg) else ""
        w(f"| {c} | {cat_ocr[c]}{flag} | {avg:.1f} | {cat_ext[c]} |")
    w("")
    w("⚠️ = today at least 2× the 20-day daily average (min 2).")
    w("")
    w("### OCR errors to fix (today)")
    w("")
    w("| Distributor | Msg ID | PO # | Category | Reviewer comment |")
    w("|---|---|---|---|---|")
    for r in sorted((r for r in today_err if r["_cls"] in OCR_CLASSES), key=lambda r: r["_dist"].lower()):
        cmt = re.sub(r"\s+", " ", r["AX Comments"]).strip().replace("|", "/")
        w(f"| {r['_dist']} | {r['Message ID']} | {r['PO Number']} | {', '.join(r['_cats'])} | {cmt} |")
    w("")
    ext_rows = [r for r in today_err if r["_cls"] in EXTERNAL_CLASSES]
    if ext_rows:
        w("<details><summary>PO / Storm Creek issues today (" + str(len(ext_rows)) + ")</summary>")
        w("")
        w("| Type | Distributor | PO # | Comment |")
        w("|---|---|---|---|")
        for r in ext_rows:
            cmt = re.sub(r"\s+", " ", r["AX Comments"]).strip().replace("|", "/")
            w(f"| {r['_cls']} | {r['_dist']} | {r['PO Number']} | {cmt} |")
        w("")
        w("</details>")
        w("")

    # ---------------- Category trend ----------------
    w("## 3. OCR error category trend")
    w("")
    weeks = sorted({week_start(d) for d in days})[-6:]
    wk_cat = defaultdict(Counter)
    wk_n = Counter()
    for r in rows:
        if r["_date"] > target:
            continue
        ws = week_start(r["_date"])
        if ws in weeks:
            if r["_cls"] in REVIEW_CLASSES:
                wk_n[ws] += 1
            if r["_cls"] in OCR_CLASSES:
                for c in r["_cats"]:
                    wk_cat[ws][c] += 1
    tot = Counter()
    for ws in weeks:
        tot.update(wk_cat[ws])
    w("OCR errors per 1,000 reviewed orders, by week (week starting Monday; current week is partial):")
    w("")
    w("| Category | " + " | ".join(ws.strftime("%b %d") for ws in weeks) + " | Trend |")
    w("|---|" + "---|" * len(weeks) + "---|")
    for c, _ in tot.most_common():
        rates = [wk_cat[ws][c] / wk_n[ws] * 1000 if wk_n[ws] else 0 for ws in weeks]
        early = sum(rates[:3]) / 3 if len(rates) >= 6 else rates[0]
        late = sum(rates[-3:]) / 3 if len(rates) >= 6 else rates[-1]
        tr = "worsening" if late > early * 1.25 and late - early > 1 else ("improving" if late < early * 0.75 and early - late > 1 else "flat")
        w(f"| {c} | " + " | ".join(f"{x:.1f}" for x in rates) + f" | {tr} |")
    w("")

    # ---------------- Accounts ----------------
    w("## 4. Account (distributor) trends")
    w("")
    d20 = defaultdict(list)
    for r in rows_on(win20):
        d20[r["_dist"]].append(r)
    today_d = {r["_dist"] for r in today_err if r["_cls"] in OCR_CLASSES}
    w(f"### Accounts with OCR errors today — history over last {len(win20)} working days")
    w("")
    w("| Distributor | Orders (21d) | OCR errors (21d) | OCR accuracy (21d) | Top categories (21d) |")
    w("|---|---|---|---|---|")
    for dname in sorted(today_d, key=lambda x: -sum(r["_cls"] in OCR_CLASSES for r in d20[x])):
        st = stats(d20[dname])
        cats = Counter(c for r in d20[dname] if r["_cls"] in OCR_CLASSES for c in r["_cats"])
        w(f"| {dname} | {st['n']} | {st['ocr']} | {pct(st['ocr_pct'])} | "
          + ", ".join(f"{c} ({k})" for c, k in cats.most_common(3)) + " |")
    w("")
    w(f"### Repeat offenders — most OCR errors in last {len(win20)} working days")
    w("")
    w("| Distributor | Orders | OCR errors | OCR accuracy | Days with an OCR error | Dominant category |")
    w("|---|---|---|---|---|---|")
    offenders = sorted(d20.items(), key=lambda kv: (-sum(r["_cls"] in OCR_CLASSES for r in kv[1]), kv[0]))
    for dname, recs in offenders[:12]:
        st = stats(recs)
        if st["ocr"] < 2:
            break
        ndays = len({r["_date"] for r in recs if r["_cls"] in OCR_CLASSES})
        cats = Counter(c for r in recs if r["_cls"] in OCR_CLASSES for c in r["_cats"])
        top = cats.most_common(1)[0]
        w(f"| {dname} | {st['n']} | {st['ocr']} | {pct(st['ocr_pct'])} | {ndays} | {top[0]} ({top[1]}) |")
    w("")
    # Moving accounts: compare last 10 working days vs the 10 before that.
    recent10 = win20[-10:]
    before10 = win20[-20:-10]
    a = defaultdict(list)
    b = defaultdict(list)
    for r in rows_on(recent10):
        a[r["_dist"]].append(r)
    for r in rows_on(before10):
        b[r["_dist"]].append(r)
    moves = []
    for dname in set(a) | set(b):
        sa, sb = stats(a[dname]), stats(b[dname])
        if sa["n"] >= 8 and sb["n"] >= 8:
            moves.append((sa["ocr_pct"] - sb["ocr_pct"], dname, sb, sa))
    moves.sort()
    worse = [m for m in moves if m[0] <= -5][:6]
    better = [m for m in reversed(moves) if m[0] >= 5][:6]
    w("### Accounts moving (OCR accuracy, last 10 working days vs previous 10; ≥8 orders in each)")
    w("")
    w("| Direction | Distributor | Prev 10d | Last 10d | Change |")
    w("|---|---|---|---|---|")
    for dlt, dname, sb, sa in worse:
        w(f"| 🔻 Worse | {dname} | {pct(sb['ocr_pct'])} ({sb['n']}) | {pct(sa['ocr_pct'])} ({sa['n']}) | {dlt:+.1f} |")
    for dlt, dname, sb, sa in better:
        w(f"| 🟢 Better | {dname} | {pct(sb['ocr_pct'])} ({sb['n']}) | {pct(sa['ocr_pct'])} ({sa['n']}) | {dlt:+.1f} |")
    if not worse and not better:
        w("| — | No account moved by 5+ points | | | |")
    w("")

    # ---------------- Daily & weekly trend ----------------
    w("## 5. Accuracy trend")
    w("")
    w("### Last 15 working days")
    w("")
    w("| Date | Reviewed | Accuracy | OCR accuracy | OCR | PO | Storm Creek |")
    w("|---|---|---|---|---|---|---|")
    for d in days[-15:]:
        s = stats(by_day[d])
        mark = " ◀" if d == target else ""
        w(f"| {d} {d.strftime('%a')}{mark} | {s['n']} | {pct(s['acc_pct'])} | {pct(s['ocr_pct'])} | {s['ocr']} | {s['po']} | {s['sc']} |")
    w("")
    w("### By month")
    w("")
    w("| Month | Reviewed | Accuracy | OCR accuracy | OCR errors/day |")
    w("|---|---|---|---|---|")
    by_m = defaultdict(list)
    for r in rows:
        if r["_date"] <= target:
            by_m[(r["_date"].year, r["_date"].month)].append(r)
    for (y, m) in sorted(by_m):
        s = stats(by_m[(y, m)])
        nd = len({r["_date"] for r in by_m[(y, m)]})
        w(f"| {datetime.date(y, m, 1).strftime('%b %Y')}{' (MTD)' if (y, m) == (target.year, target.month) else ''} | "
          f"{s['n']:,} | {pct(s['acc_pct'])} | {pct(s['ocr_pct'])} | {s['ocr']/nd:.1f} |")
    w("")

    # ---------------- Where to improve ----------------
    w("## 6. Where improvement is needed")
    w("")
    tot20 = sum(win_ocr.values()) or 1
    w(f"Based on the last {len(last20)} working days before today ({sum(1 for r in rows_on(last20) if r['_cls'] in OCR_CLASSES)} OCR-flagged orders):")
    w("")
    for i, (c, k) in enumerate(win_ocr.most_common(4), 1):
        accts = Counter(r["_dist"] for r in rows_on(win20) if r["_cls"] in OCR_CLASSES and c in r["_cats"])
        top = ", ".join(f"{a_} ({n_})" for a_, n_ in accts.most_common(3))
        w(f"{i}. **{c}** — {k} errors ({k/tot20*100:.0f}% of OCR error tags). Most hit: {top}.")
    w("")
    focus = [o for o in offenders[:5] if sum(r["_cls"] in OCR_CLASSES for r in o[1]) >= 3]
    if focus:
        w("**Account-specific fine-tuning candidates** (3+ OCR errors in 21 days): "
          + "; ".join(f"{d_} ({sum(r['_cls'] in OCR_CLASSES for r in rs)})" for d_, rs in focus) + ".")
        w("")
    if worse:
        w("**Regressions to investigate:** " + ", ".join(f"{m[1]} ({m[0]:+.1f} pts)" for m in worse) + ".")
        w("")
    ff = [r for r in by_day[target] if r["_cls"] == ACCURATE and re.search(r"flag", r["AX Comments"], re.I)]
    ff20 = [r for r in rows_on(win20) if r["_cls"] == ACCURATE and re.search(r"flag", r["AX Comments"], re.I)]
    if ff20:
        w(f"**False flags:** {len(ff)} accurate orders today (and {len(ff20)} in 21 days) were flagged for "
          "review on fields that were actually correct — worth tightening the confidence rules to cut reviewer load.")
        w("")

    # ---------------- Associates ----------------
    w("## 7. Reviewer volume today")
    w("")
    w("| Processed by | Reviewed | Flagged | OCR flagged |")
    w("|---|---|---|---|")
    pb = defaultdict(list)
    for r in by_day[target]:
        pb[r.get("Processed By", "").strip() or "(blank)"].append(r)
    for name, recs in sorted(pb.items(), key=lambda kv: -len(kv[1])):
        s = stats(recs)
        w(f"| {name} | {s['n']} | {s['ocr'] + s['po'] + s['sc']} | {s['ocr']} |")
    w("")
    return "\n".join(L)


def main():
    if len(sys.argv) not in (3, 4):
        print(__doc__)
        sys.exit(1)
    rows = load_rows(sys.argv[1])
    if len(sys.argv) == 4:
        target = datetime.date.fromisoformat(sys.argv[3])
    else:
        reviewed_days = {r["_date"] for r in rows if r["_cls"] in REVIEW_CLASSES}
        target = max(d for d in reviewed_days if d <= datetime.date.today())
    with open(sys.argv[2], "w", encoding="utf-8") as f:
        f.write(render(rows, target))
    print(f"Wrote report for {target} to {sys.argv[2]}")


if __name__ == "__main__":
    main()
