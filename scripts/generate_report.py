#!/usr/bin/env python3
"""
Generates the Storm Creek daily OCR accuracy/error report from a CSV export
of the "Live Orders" sheet in the tracker spreadsheet:
https://docs.google.com/spreadsheets/d/1SGFQmGZ59tKD4tdWKG3o1acZsZtZM85kN3sbUKUSGH4

Usage:
    python3 generate_report.py <live_orders.csv> <output_report.md> [YYYY-MM-DD]

The optional date picks the day to report on. By default it is the latest
date on which reviewers have filled in "Issue related" for most rows (the
current day is usually still being reviewed when the job runs).

Required columns (others are ignored, order does not matter):
Date, Week#, Processed By, Order Status, PO Number, Distributor,
AX Comments, Issue related
"""
import csv
import datetime
import re
import sys
from collections import Counter, defaultdict

ACCURATE = "Accurate Orders"
OCR_CATS = ("OCR Issue", "OCR / Email Format")  # attributable to the OCR app
PO_CAT = "PO Issue"                              # customer PO was incomplete
SC_CAT = "Storm Creek Issue"                     # client-side data (API, PPC)
ERROR_CATS = OCR_CATS + (PO_CAT, SC_CAT)

# Field-level themes, matched against the reviewer's "AX Comments".
# One order can carry several themes.
THEMES = [
    ("STC (State To Credit)", r"\bSTC\b|state to credit"),
    ("Reporting Group / AIM", r"reporting group|\bRG\b|\bAIM\b|facilis"),
    ("Account number / shipping acct", r"account (number|no|id)|acct|shipping account"),
    ("PO total", r"po total"),
    ("Ship-to / address lines", r"ship ?to|address|address line|line 2|attn"),
    ("Company name", r"company name"),
    ("Ship method / carrier", r"ship(ping)? method|carrier|ups|fedex|ground|2nd day|overnight"),
    ("Product color", r"colou?r"),
    ("Product size", r"\bsize\b|\b[2-6]?x?l\b|\bxs\b"),
    ("Part ID / product code", r"part ?id|product (id|code)|\bsku\b|style"),
    ("Line items / products missing", r"products? (were|was) not captured|line items?|items? (were|was) not captured|missing line"),
    ("Quantity", r"\bqty\b|quantit"),
    ("Order type", r"order type"),
    ("PO number", r"po ?(number|#|no)"),
    ("Contact / email", r"contact|e-?mail"),
    ("Dates (in-hands / ship)", r"in[- ]hands?|ship date|due date"),
    ("Decoration / imprint", r"decorat|imprint|embroider|logo"),
]
THEME_RX = [(n, re.compile(p, re.IGNORECASE)) for n, p in THEMES]

FALSE_FLAG_RX = re.compile(r"flagged for (.+?)(?: which| that|,|$)", re.IGNORECASE)


def parse_date(s):
    try:
        m, d, y = s.strip().split("/")
        return datetime.date(int(y), int(m), int(d))
    except ValueError:
        return None


def load_rows(path):
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            r = {(k or "").strip(): (v or "").strip() for k, v in r.items()}
            d = parse_date(r.get("Date", ""))
            if not d:
                continue
            r["_date"] = d
            r["_cat"] = r.get("Issue related", "")
            rows.append(r)
    return rows


def themes_of(comment):
    return [n for n, rx in THEME_RX if rx.search(comment)] or ["Other / unclassified"]


def stats(recs):
    reviewed = [r for r in recs if r["_cat"]]
    n = len(reviewed)
    c = Counter(r["_cat"] for r in reviewed)
    ocr = sum(c[k] for k in OCR_CATS)
    return dict(
        logged=len(recs), reviewed=n, accurate=c[ACCURATE], ocr=ocr,
        po=c[PO_CAT], sc=c[SC_CAT],
        acc=(c[ACCURATE] / n * 100) if n else None,
        # Share of reviewed orders with no OCR-attributable error
        ocr_acc=((n - ocr) / n * 100) if n else None,
    )


def pct(v):
    return "–" if v is None else f"{v:.1f}%"


def delta(a, b):
    if a is None or b is None:
        return "–"
    d = a - b
    arrow = "▲" if d > 0.05 else ("▼" if d < -0.05 else "■")
    return f"{arrow} {d:+.1f} pts"


def pick_target_day(by_date):
    for d in sorted(by_date, reverse=True):
        recs = by_date[d]
        if sum(1 for r in recs if r["_cat"]) >= 0.8 * len(recs):
            return d
    return max(by_date)


def esc(s, n=180):
    s = s.replace("|", "/").replace("\n", " ")
    return s if len(s) <= n else s[: n - 1] + "…"


def render(rows, target):
    by_date = defaultdict(list)
    for r in rows:
        by_date[r["_date"]].append(r)
    days = sorted(by_date)
    if target not in by_date:
        raise SystemExit(f"No rows for {target}")
    idx = days.index(target)
    prior5 = days[max(0, idx - 5):idx]
    last7 = days[max(0, idx - 6):idx + 1]
    prev7 = days[max(0, idx - 13):max(0, idx - 6)]
    last30 = [d for d in days[:idx + 1] if d > target - datetime.timedelta(days=30)]

    def recs(ds):
        return [r for d in ds for r in by_date[d]]

    t_recs = by_date[target]
    T = stats(t_recs)
    P5 = stats(recs(prior5))
    L7, PV7 = stats(recs(last7)), stats(recs(prev7))
    L30 = stats(recs(last30))
    ALL = stats(rows)

    out = []
    w = out.append
    w(f"# Storm Creek OCR Daily Report — {target:%a %d %b %Y}")
    w("")
    w(f"Source: *Live Orders* tab, {len(rows):,} logged orders from {days[0]} to {days[-1]}. "
      f"Report day = latest fully-reviewed day ({target}).")
    pending = [d for d in days if d > target]
    for d in pending:
        s = stats(by_date[d])
        w(f"Note: {d} has {s['logged']} orders logged, {s['reviewed']} reviewed so far — "
          "not included in today's numbers.")
    w("")
    w("**Accuracy** = accurate orders ÷ reviewed orders. **OCR accuracy** leaves out orders "
      "whose only problem was the customer's PO or Storm Creek data, so it measures the OCR "
      "app alone.")
    w("")

    # ---------- Headline ----------
    w("## 1. Headline")
    w("")
    w("| Metric | Report day | Prior 5 days | Δ vs prior 5 | Last 30 days | All-time |")
    w("|---|---|---|---|---|---|")
    w(f"| Orders reviewed | {T['reviewed']} | {P5['reviewed']} | | {L30['reviewed']:,} | {ALL['reviewed']:,} |")
    w(f"| Overall accuracy | **{pct(T['acc'])}** | {pct(P5['acc'])} | {delta(T['acc'], P5['acc'])} | {pct(L30['acc'])} | {pct(ALL['acc'])} |")
    w(f"| OCR accuracy | **{pct(T['ocr_acc'])}** | {pct(P5['ocr_acc'])} | {delta(T['ocr_acc'], P5['ocr_acc'])} | {pct(L30['ocr_acc'])} | {pct(ALL['ocr_acc'])} |")
    w(f"| OCR errors | {T['ocr']} | {P5['ocr']} | | {L30['ocr']} | {ALL['ocr']} |")
    w(f"| PO errors (customer) | {T['po']} | {P5['po']} | | {L30['po']} | {ALL['po']} |")
    w(f"| Storm Creek errors | {T['sc']} | {P5['sc']} | | {L30['sc']} | {ALL['sc']} |")
    w("")
    w(f"Week over week (last 7 logged days vs the 7 before): overall {pct(L7['acc'])} vs "
      f"{pct(PV7['acc'])} ({delta(L7['acc'], PV7['acc'])}); OCR {pct(L7['ocr_acc'])} vs "
      f"{pct(PV7['ocr_acc'])} ({delta(L7['ocr_acc'], PV7['ocr_acc'])}).")
    w("")

    # ---------- Priorities (computed below, inserted here) ----------
    prio_at = len(out)

    # ---------- Daily trend ----------
    w("## 3. Daily trend (last 15 logged days)")
    w("")
    w("| Date | Reviewed | Accuracy | OCR accuracy | OCR | PO | Storm Creek |")
    w("|---|---|---|---|---|---|---|")
    for d in days[max(0, idx - 14):idx + 1]:
        s = stats(by_date[d])
        mark = " ◀" if d == target else ""
        w(f"| {d:%a %m/%d}{mark} | {s['reviewed']} | {pct(s['acc'])} | {pct(s['ocr_acc'])} | "
          f"{s['ocr']} | {s['po']} | {s['sc']} |")
    w("")

    # ---------- Monthly / weekly ----------
    w("### Monthly trend")
    w("")
    w("| Month | Reviewed | Accuracy | OCR accuracy | OCR errors/100 orders |")
    w("|---|---|---|---|---|")
    by_month = defaultdict(list)
    for r in rows:
        if r["_date"] <= target:
            by_month[r["_date"].strftime("%Y-%m")].append(r)
    for m in sorted(by_month):
        s = stats(by_month[m])
        rate = s["ocr"] / s["reviewed"] * 100 if s["reviewed"] else 0
        w(f"| {m} | {s['reviewed']:,} | {pct(s['acc'])} | {pct(s['ocr_acc'])} | {rate:.1f} |")
    w("")

    # ---------- Error categorisation ----------
    def theme_counts(rs, cats):
        c = Counter()
        for r in rs:
            if r["_cat"] in cats:
                for t in themes_of(r.get("AX Comments", "")):
                    c[t] += 1
        return c

    tc_day = theme_counts(t_recs, OCR_CATS)
    tc_7 = theme_counts(recs(last7), OCR_CATS)
    tc_p7 = theme_counts(recs(prev7), OCR_CATS)
    tc_30 = theme_counts(recs(last30), OCR_CATS)
    w("## 4. OCR error categories (which fields the OCR gets wrong)")
    w("")
    w("Grouped from reviewer comments on OCR-attributed orders. One order can hit several fields.")
    w("")
    w("| Field / theme | Report day | Last 7 days | Prior 7 days | 7-day trend | Last 30 days |")
    w("|---|---|---|---|---|---|")
    names = sorted(set(tc_30) | set(tc_7) | set(tc_day), key=lambda n: (-tc_7[n], -tc_30[n]))
    for n in names:
        a, b = tc_7[n], tc_p7[n]
        tr = "▲ rising" if a > b else ("▼ falling" if a < b else "■ flat")
        w(f"| {n} | {tc_day[n]} | {a} | {b} | {tr} | {tc_30[n]} |")
    w("")

    po_30 = theme_counts(recs(last30), (PO_CAT,))
    w("### PO (customer-side) issue themes, last 30 days")
    w("")
    w("Not OCR defects. Repeat themes here suggest default rules to add, e.g. a fallback "
      "address or color.")
    w("")
    w("| Theme | Orders |")
    w("|---|---|")
    for n, c in po_30.most_common(8):
        w(f"| {n} | {c} |")
    w("")

    # ---------- Report-day detail ----------
    w("## 5. Report-day error log (your fix list)")
    w("")
    errs = [r for r in t_recs if r["_cat"] in ERROR_CATS]
    errs.sort(key=lambda r: (ERROR_CATS.index(r["_cat"]), r.get("Distributor", "")))
    if not errs:
        w("_No errors flagged._")
    else:
        w("| # | Category | Distributor | PO | Fields | Reviewer comment |")
        w("|---|---|---|---|---|---|")
        for i, r in enumerate(errs, 1):
            th = ", ".join(themes_of(r.get("AX Comments", "")))
            w(f"| {i} | {r['_cat']} | {esc(r.get('Distributor', ''), 40)} | "
              f"{esc(r.get('PO Number', ''), 25)} | {th} | {esc(r.get('AX Comments', ''))} |")
    w("")

    # ---------- Accounts ----------
    w("## 6. Account (distributor) trends")
    w("")
    acct14 = defaultdict(list)
    for d in days[max(0, idx - 13):idx + 1]:
        for r in by_date[d]:
            if r.get("Distributor"):
                acct14[r["Distributor"]].append(r)
    repeat = []
    for a, rs in acct14.items():
        s = stats(rs)
        if s["ocr"] >= 2:
            first = min(r["_date"] for r in rs if r["_cat"] in OCR_CATS)
            last = max(r["_date"] for r in rs if r["_cat"] in OCR_CATS)
            th = Counter(t for r in rs if r["_cat"] in OCR_CATS for t in themes_of(r.get("AX Comments", "")))
            repeat.append((s["ocr"], a, s, first, last, th))
    repeat.sort(key=lambda x: (-x[0], x[2]["ocr_acc"] or 0))
    w("### Repeat OCR failures: last 14 logged days (2+ OCR errors)")
    w("")
    if not repeat:
        w("_None._")
    else:
        w("| Distributor | Orders | OCR errors | OCR accuracy | First → last error | Top fields |")
        w("|---|---|---|---|---|---|")
        for n, a, s, f, l, th in repeat[:15]:
            top = ", ".join(f"{k} ({v})" for k, v in th.most_common(3))
            w(f"| {esc(a, 45)} | {s['reviewed']} | {n} | {pct(s['ocr_acc'])} | {f:%m/%d} → {l:%m/%d} | {top} |")
    w("")

    acct30 = defaultdict(list)
    for r in recs(last30):
        if r.get("Distributor"):
            acct30[r["Distributor"]].append(r)
    acctP = defaultdict(list)
    prev30 = [d for d in days if target - datetime.timedelta(days=60) < d <= target - datetime.timedelta(days=30)]
    for r in recs(prev30):
        if r.get("Distributor"):
            acctP[r["Distributor"]].append(r)
    rows30 = []
    for a, rs in acct30.items():
        s = stats(rs)
        if s["reviewed"] >= 10:
            sp = stats(acctP.get(a, []))
            rows30.append((s["ocr_acc"], a, s, sp))
    rows30.sort(key=lambda x: (x[0], -x[2]["reviewed"]))
    w("### Lowest OCR accuracy: last 30 days (accounts with 10+ reviewed orders)")
    w("")
    w("| Distributor | Orders | Accuracy | OCR accuracy | OCR acc. prior 30 days | Change |")
    w("|---|---|---|---|---|---|")
    for oa, a, s, sp in rows30[:12]:
        w(f"| {esc(a, 45)} | {s['reviewed']} | {pct(s['acc'])} | {pct(oa)} | "
          f"{pct(sp['ocr_acc'])} | {delta(oa, sp['ocr_acc'])} |")
    w("")

    # ---------- False flags ----------
    ff = Counter()
    for r in recs(last7):
        if r["_cat"] == ACCURATE:
            m = FALSE_FLAG_RX.search(r.get("AX Comments", ""))
            if m:
                for t in themes_of(m.group(1)):
                    ff[t] += 1
    ff_total = sum(1 for r in recs(last7) if r["_cat"] == ACCURATE and FALSE_FLAG_RX.search(r.get("AX Comments", "")))
    w("## 7. False flags: correct fields the app flagged for review (last 7 days)")
    w("")
    w(f"{ff_total} accurate orders still raised a review flag on a field that was correct. "
      "These cost reviewer time without catching anything, so the flag thresholds for these fields are worth tuning.")
    w("")
    if ff:
        w("| Field flagged | Orders |")
        w("|---|---|")
        for n, c in ff.most_common(8):
            w(f"| {n} | {c} |")
        w("")

    # ---------- Associates ----------
    w("## 8. Reviewer volume: report day")
    w("")
    w("| Processed by | Reviewed | Errors logged | OCR errors |")
    w("|---|---|---|---|")
    by_a = defaultdict(list)
    for r in t_recs:
        by_a[r.get("Processed By") or "(blank)"].append(r)
    for a, rs in sorted(by_a.items(), key=lambda x: -len(x[1])):
        s = stats(rs)
        w(f"| {a} | {s['reviewed']} | {s['ocr'] + s['po'] + s['sc']} | {s['ocr']} |")
    w("")

    # ---------- Priorities ----------
    pr = ["## 2. Where improvement is needed", ""]
    rising = [n for n in names if tc_7[n] > tc_p7[n] and tc_7[n] >= 3]
    top7 = [n for n, _ in tc_7.most_common(3)]
    i = 1
    if top7:
        pr.append(f"{i}. **Biggest OCR error fields (last 7 days):** " +
                  ", ".join(f"{n} ({tc_7[n]})" for n in top7) + ".")
        i += 1
    if rising:
        pr.append(f"{i}. **Getting worse week over week:** " +
                  ", ".join(f"{n} ({tc_p7[n]} → {tc_7[n]})" for n in rising[:4]) + ".")
        i += 1
    if repeat:
        pr.append(f"{i}. **Repeat-failure accounts (14 days):** " +
                  ", ".join(f"{a} ({n} OCR errors)" for n, a, *_ in repeat[:5]) +
                  ". These probably need account-specific template or parsing fixes.")
        i += 1
    if T["po"] > T["ocr"]:
        pr.append(f"{i}. On the report day, **customer PO gaps ({T['po']}) outnumbered OCR errors "
                  f"({T['ocr']})**. Default-handling rules (missing ship-to, unavailable color or size) "
                  "would remove more review work than OCR fixes.")
        i += 1
    if ff:
        n, c = ff.most_common(1)[0]
        pr.append(f"{i}. **False-flag noise:** '{n}' was flagged on {c} correct orders this week. "
                  "Raise the confidence threshold for that field.")
        i += 1
    pr.append("")
    out[prio_at:prio_at] = pr
    return "\n".join(out)


def main():
    if len(sys.argv) not in (3, 4):
        print(__doc__)
        sys.exit(1)
    rows = load_rows(sys.argv[1])
    by_date = defaultdict(list)
    for r in rows:
        by_date[r["_date"]].append(r)
    target = (datetime.date.fromisoformat(sys.argv[3]) if len(sys.argv) == 4
              else pick_target_day(by_date))
    with open(sys.argv[2], "w", encoding="utf-8") as f:
        f.write(render(rows, target))
    print(f"Wrote report for {target} to {sys.argv[2]}")


if __name__ == "__main__":
    main()
