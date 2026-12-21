#!/usr/bin/env python3
"""
Generates the Storm Creek daily OCR accuracy/error report from a CSV export
of the "Live Orders" sheet in the tracker spreadsheet:
https://docs.google.com/spreadsheets/d/1SGFQmGZ59tKD4tdWKG3o1acZsZtZM85kN3sbUKUSGH4

Usage:
    python3 generate_report.py <live_orders.csv> <output_report.md> [report_date YYYY-MM-DD]

Required columns (extra columns are ignored):
Date, Week#, Processed By, Order Status, PO Number, Distributor, AX Comments,
Issue related. Optional: Secondary Cat for OCR Issue.

Metrics
- "Order accuracy"  = Accurate Orders / classified orders (any issue counts).
- "OCR accuracy"    = 1 - (OCR Issue + OCR / Email Format) / classified orders.
  This is the number the OCR/logic team owns; PO Issue (customer PO problems)
  and Storm Creek Issue (catalog/PPC) are not OCR defects.
- Rows with a Date but no "Issue related" value (mostly File Rejected /
  duplicates) are reported as "unclassified" and excluded from denominators.
"""
import csv
import re
import sys
import datetime
from collections import Counter, defaultdict

ACCURATE = "Accurate Orders"
OCR_CATS = ("OCR Issue", "OCR / Email Format")
OTHER_CATS = ("PO Issue", "Storm Creek Issue")
ALL_CATS = (ACCURATE,) + OCR_CATS + OTHER_CATS

# Comment themes (an order can match several). Order matters only for display.
THEMES = {
    "STC / Reporting Group / AIM": r"\bSTC\b|state to credit|reporting group|\bRG\b|\bAIM\b|facilis",
    "Account number": r"account (number|no|#|id)|acct",
    "Ship-to / address": r"ship ?to|shipping address|address|secondline|second line",
    "Ship method / carrier": r"ship(ping)? method|carrier|ground|next day|2nd day|will call|pickup|pick up|\bUPS\b|fedex",
    "Part ID / line / product not captured": r"part ?id|product id|product details|line item|line(s)? (was|were) (not|missing)|missing line|\bsku\b|item was not captured|product was not captured",
    "Color": r"\bcolou?r\b|\bblack\b|\bnavy\b|\bgr[ae]y\b",
    "Size": r"\bsize\b",
    "Quantity": r"\bqty\b|quantity",
    "PO number": r"po number|po#|po #",
    "PO total / price": r"po total|price|amount",
    "Order type (PSST etc.)": r"order type|psst",
    "Contact / email": r"contact|e-?mail",
    "Company name missing": r"company name",
    "Not available in PPC (catalog)": r"not available|unavailable|ppc",
    "Duplicate": r"duplicate",
}


def parse_date(s):
    s = s.strip()
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%m/%d/%y"):
        try:
            return datetime.datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def clean(s):
    return " ".join((s or "").split())


def load_rows(csv_path):
    rows = []
    with open(csv_path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            d = parse_date(r.get("Date", ""))
            if not d:
                continue
            r = {k.strip(): clean(v) for k, v in r.items() if k}
            r["_date"] = d
            cat = r.get("Issue related", "")
            r["_cat"] = next((c for c in ALL_CATS if c.lower() == cat.lower()), cat)
            r["_dist"] = r.get("Distributor", "") or "(blank)"
            rows.append(r)
    return rows


def classified(rows):
    return [r for r in rows if r["_cat"] in ALL_CATS]


def stats(rows):
    rs = classified(rows)
    n = len(rs)
    acc = sum(r["_cat"] == ACCURATE for r in rs)
    ocr = sum(r["_cat"] in OCR_CATS for r in rs)
    po = sum(r["_cat"] == "PO Issue" for r in rs)
    sc = sum(r["_cat"] == "Storm Creek Issue" for r in rs)
    return dict(n=n, acc=acc, ocr=ocr, po=po, sc=sc,
                acc_pct=acc / n * 100 if n else 0.0,
                ocr_acc_pct=(1 - ocr / n) * 100 if n else 0.0,
                unclassified=len(rows) - n)


def themes_of(r):
    c = r.get("AX Comments", "")
    return [t for t, p in THEMES.items() if re.search(p, c, re.IGNORECASE)] or ["Other / uncategorized"]


def theme_counts(rows):
    cnt = Counter()
    for r in rows:
        for t in themes_of(r):
            cnt[t] += 1
    return cnt


def pct(a, b):
    return a / b * 100 if b else 0.0


def arrow(delta, good_up=True):
    if abs(delta) < 0.05:
        return "→"
    up = delta > 0
    return ("▲" if up else "▼") + ("" if up == good_up else " ⚠")


def fmt_delta(delta):
    return f"{delta:+.1f} pts"


def render_report(rows, report_date):
    days = sorted({r["_date"] for r in rows if r["_date"] <= report_date})
    if not days:
        return f"# Storm Creek OCR Daily Report — {report_date}\n\nNo logged orders found.\n"
    by_day = defaultdict(list)
    for r in rows:
        by_day[r["_date"]].append(r)

    latest = days[-1]
    prev = days[-2] if len(days) > 1 else None
    last5 = days[-5:]
    prior20 = days[-25:-5]
    last10 = days[-10:]
    prior10 = days[-20:-10]

    def collect(ds):
        return [r for d in ds for r in by_day[d]]

    L, P = stats(by_day[latest]), stats(by_day[prev]) if prev else None
    W5, W20 = stats(collect(last5)), stats(collect(prior20))
    ALL = stats(collect(days))

    out = []
    w = out.append
    w(f"# Storm Creek OCR Daily Report — {report_date}")
    w("")
    stale = (report_date - latest).days
    w(f"Source: \"Live Orders\" tab · {ALL['n']:,} classified orders logged {days[0]} → {latest} "
      f"({len(days)} working days). Latest logged day: **{latest} ({latest:%a})**"
      + (f" — {stale} day(s) before this run (weekend/no new rows)." if stale > 1 else "."))
    w("")

    # ---------------- Headline ----------------
    w("## 1. Headline")
    w("")
    w("| Metric | Latest day | Prev day | Last 5 days | Prior 20 days | All-time |")
    w("|---|---|---|---|---|---|")
    for label, key in (("Order accuracy", "acc_pct"), ("OCR accuracy (OCR-owned errors only)", "ocr_acc_pct")):
        pv = f"{P[key]:.1f}%" if P else "–"
        w(f"| {label} | **{L[key]:.1f}%** | {pv} | {W5[key]:.1f}% | {W20[key]:.1f}% | {ALL[key]:.1f}% |")
    w(f"| Orders classified | {L['n']} | {P['n'] if P else '–'} | {W5['n']} | {W20['n']} | {ALL['n']:,} |")
    w(f"| OCR issues | {L['ocr']} | {P['ocr'] if P else '–'} | {W5['ocr']} | {W20['ocr']} | {ALL['ocr']:,} |")
    w(f"| PO issues (customer PO) | {L['po']} | {P['po'] if P else '–'} | {W5['po']} | {W20['po']} | {ALL['po']:,} |")
    w(f"| Storm Creek issues | {L['sc']} | {P['sc'] if P else '–'} | {W5['sc']} | {W20['sc']} | {ALL['sc']:,} |")
    w("")
    bullets = []
    if P:
        d = L["ocr_acc_pct"] - P["ocr_acc_pct"]
        bullets.append(f"OCR accuracy {arrow(d)} {fmt_delta(d)} vs previous day ({prev}).")
    d = W5["ocr_acc_pct"] - W20["ocr_acc_pct"]
    bullets.append(f"5-day OCR accuracy {arrow(d)} {fmt_delta(d)} vs the prior 20 working days.")
    d = W5["acc_pct"] - W20["acc_pct"]
    bullets.append(f"5-day order accuracy {arrow(d)} {fmt_delta(d)} vs the prior 20 working days.")
    if L["unclassified"]:
        bullets.append(f"{L['unclassified']} row(s) on {latest} have no 'Issue related' value "
                       "(usually File Rejected / duplicates) and are excluded.")
    for b in bullets:
        w(f"- {b}")
    w("")

    # ---------------- Trend ----------------
    w("## 2. Trend")
    w("")
    w("### Weekly")
    w("")
    w("| Week starting | Days | Orders | Order acc. | OCR acc. | OCR | PO | SC |")
    w("|---|---|---|---|---|---|---|---|")
    weeks = defaultdict(list)
    for d in days:
        weeks[d - datetime.timedelta(days=d.weekday())].append(d)
    for wk in sorted(weeks)[-8:]:
        s = stats(collect(weeks[wk]))
        w(f"| {wk} | {len(weeks[wk])} | {s['n']} | {s['acc_pct']:.1f}% | {s['ocr_acc_pct']:.1f}% | "
          f"{s['ocr']} | {s['po']} | {s['sc']} |")
    w("")
    w("### Last 10 working days")
    w("")
    w("| Date | Orders | Order acc. | OCR acc. | OCR | PO | SC |")
    w("|---|---|---|---|---|---|---|")
    for d in last10:
        s = stats(by_day[d])
        w(f"| {d} {d:%a} | {s['n']} | {s['acc_pct']:.1f}% | {s['ocr_acc_pct']:.1f}% | "
          f"{s['ocr']} | {s['po']} | {s['sc']} |")
    w("")

    # ---------------- Error categorization ----------------
    def ocr_rows(rs):
        return [r for r in classified(rs) if r["_cat"] in OCR_CATS]

    def nonacc_rows(rs):
        return [r for r in classified(rs) if r["_cat"] != ACCURATE]

    w("## 3. Error categorization")
    w("")
    w("Themes are matched from reviewer 'AX Comments'; one order can carry several themes.")
    w("")
    l_ocr, w5_ocr, w20_ocr = ocr_rows(by_day[latest]), ocr_rows(collect(last5)), ocr_rows(collect(prior20))
    tl, t5, t20 = theme_counts(l_ocr), theme_counts(w5_ocr), theme_counts(w20_ocr)
    w("### OCR-owned errors by theme (rate per 100 classified orders)")
    w("")
    w("| Theme | Latest day | Last 5 days | Prior 20 days | 5d vs 20d |")
    w("|---|---|---|---|---|")
    rated = []
    for t in set(t5) | set(t20) | set(tl):
        r5, r20 = pct(t5[t], W5["n"]), pct(t20[t], W20["n"])
        rated.append((t, tl[t], t5[t], r5, t20[t], r20))
    rated.sort(key=lambda x: (-x[2], -x[4]))
    for t, cl, c5, r5, c20, r20 in rated:
        w(f"| {t} | {cl} | {c5} ({r5:.2f}) | {c20} ({r20:.2f}) | {arrow(r5 - r20, good_up=False)} |")
    w("")

    nl = nonacc_rows(by_day[latest])
    w(f"### All flagged orders on {latest} ({len(nl)})")
    w("")
    w("| Category | Account | PO | Reviewer comment |")
    w("|---|---|---|---|")
    order = {c: i for i, c in enumerate(OCR_CATS + OTHER_CATS)}
    for r in sorted(nl, key=lambda r: (order.get(r["_cat"], 9), r["_dist"])):
        c = r.get("AX Comments", "").replace("|", "/")
        w(f"| {r['_cat']} | {r['_dist']} | {r.get('PO Number', '')} | {c[:220]} |")
    w("")

    # ---------------- Accounts ----------------
    w("## 4. Accounts (distributors)")
    w("")
    a10, a_prev = defaultdict(list), defaultdict(list)
    for r in collect(last10):
        a10[r["_dist"]].append(r)
    for r in collect(prior10):
        a_prev[r["_dist"]].append(r)

    w("### Highest OCR error volume — last 10 working days")
    w("")
    w("| Account | Orders | OCR issues | OCR acc. | Prior 10d OCR acc. | Change | Top themes |")
    w("|---|---|---|---|---|---|---|")
    ranked = []
    for dist, rs in a10.items():
        s = stats(rs)
        if s["ocr"] == 0:
            continue
        sp = stats(a_prev.get(dist, []))
        tops = ", ".join(f"{t} ({c})" for t, c in theme_counts(ocr_rows(rs)).most_common(2))
        ranked.append((dist, s, sp, tops))
    ranked.sort(key=lambda x: (-x[1]["ocr"], x[1]["ocr_acc_pct"]))
    for dist, s, sp, tops in ranked[:12]:
        prior = f"{sp['ocr_acc_pct']:.1f}% ({sp['n']})" if sp["n"] else "new"
        chg = arrow(s["ocr_acc_pct"] - sp["ocr_acc_pct"]) if sp["n"] else ""
        w(f"| {dist} | {s['n']} | {s['ocr']} | {s['ocr_acc_pct']:.1f}% | {prior} | {chg} | {tops} |")
    w("")

    w("### Getting worse (≥8 orders in both windows, OCR accuracy down ≥5 pts)")
    w("")
    worse, better = [], []
    for dist, rs in a10.items():
        s, sp = stats(rs), stats(a_prev.get(dist, []))
        if s["n"] >= 8 and sp["n"] >= 8:
            dlt = s["ocr_acc_pct"] - sp["ocr_acc_pct"]
            if dlt <= -5:
                worse.append((dist, s, sp, dlt))
            elif dlt >= 5:
                better.append((dist, s, sp, dlt))
    worse.sort(key=lambda x: x[3])
    better.sort(key=lambda x: -x[3])
    if worse:
        w("| Account | Prior 10d | Last 10d | Change |")
        w("|---|---|---|---|")
        for dist, s, sp, dlt in worse[:10]:
            w(f"| {dist} | {sp['ocr_acc_pct']:.1f}% ({sp['n']}) | {s['ocr_acc_pct']:.1f}% ({s['n']}) | {fmt_delta(dlt)} |")
    else:
        w("None.")
    w("")
    w("### Improving (same thresholds, OCR accuracy up ≥5 pts)")
    w("")
    if better:
        w("| Account | Prior 10d | Last 10d | Change |")
        w("|---|---|---|---|")
        for dist, s, sp, dlt in better[:10]:
            w(f"| {dist} | {sp['ocr_acc_pct']:.1f}% ({sp['n']}) | {s['ocr_acc_pct']:.1f}% ({s['n']}) | {fmt_delta(dlt)} |")
    else:
        w("None.")
    w("")

    # Chronic: OCR issue on >=3 distinct days in last 20 working days
    last20 = days[-20:]
    chronic = defaultdict(set)
    chronic_themes = defaultdict(Counter)
    for r in ocr_rows(collect(last20)):
        chronic[r["_dist"]].add(r["_date"])
        for t in themes_of(r):
            chronic_themes[r["_dist"]][t] += 1
    chron = sorted(((d, len(s)) for d, s in chronic.items() if len(s) >= 3), key=lambda x: -x[1])
    w("### Chronic accounts (OCR errors on 3+ separate days in the last 20 working days)")
    w("")
    if chron:
        w("| Account | Days with OCR errors | Recurring themes |")
        w("|---|---|---|")
        for d, n in chron[:12]:
            tops = ", ".join(f"{t} ({c})" for t, c in chronic_themes[d].most_common(3))
            w(f"| {d} | {n} | {tops} |")
    else:
        w("None.")
    w("")

    # ---------------- Reviewers ----------------
    w("## 5. Reviewer volume & flag rate — last 5 working days")
    w("")
    w("| Processed By | Orders | Flagged | OCR flagged | OCR flag rate |")
    w("|---|---|---|---|---|")
    by_rev = defaultdict(list)
    for r in classified(collect(last5)):
        by_rev[r.get("Processed By", "") or "(blank)"].append(r)
    for rev, rs in sorted(by_rev.items(), key=lambda x: -len(x[1])):
        s = stats(rs)
        w(f"| {rev} | {s['n']} | {s['n'] - s['acc']} | {s['ocr']} | {pct(s['ocr'], s['n']):.1f}% |")
    w("")
    w("(A high flag rate may mean a stricter reviewer or a harder account mix, not worse OCR — use it to spot inconsistency.)")
    w("")

    # ---------------- Where to act ----------------
    w("## 6. Where improvement is needed (auto-ranked)")
    w("")
    acts = []
    for t, cl, c5, r5, c20, r20 in rated:
        if t in ("Duplicate", "Not available in PPC (catalog)", "Company name missing"):
            continue
        if c5 == 0:
            continue
        accts = Counter(r["_dist"] for r in w5_ocr if t in themes_of(r))
        ex = next((r.get("AX Comments", "") for r in w5_ocr if t in themes_of(r)), "")
        acts.append((c5, t, r5, r20, accts, ex))
    acts.sort(key=lambda x: -x[0])
    for i, (c5, t, r5, r20, accts, ex) in enumerate(acts[:6], 1):
        trend = "rising" if r5 > r20 + 0.05 else ("falling" if r5 < r20 - 0.05 else "flat")
        top_accts = ", ".join(f"{a} ({c})" for a, c in accts.most_common(3))
        w(f"{i}. **{t}** — {c5} OCR errors in last 5 days ({r5:.2f}/100 orders, {trend} vs {r20:.2f}). "
          f"Top accounts: {top_accts}. Example: _\"{ex[:160]}\"_")
    w("")
    if W5["po"] or W5["sc"]:
        po_t = theme_counts([r for r in classified(collect(last5)) if r["_cat"] in OTHER_CATS]).most_common(4)
        w("Non-OCR (PO / Storm Creek) issues last 5 days, for context: "
          + ", ".join(f"{t} ({c})" for t, c in po_t) + ".")
        w("")
    return "\n".join(out)


def main():
    if len(sys.argv) not in (3, 4):
        print(__doc__)
        sys.exit(1)
    csv_path, out_path = sys.argv[1], sys.argv[2]
    report_date = (datetime.date.fromisoformat(sys.argv[3]) if len(sys.argv) == 4
                   else datetime.date.today())
    rows = load_rows(csv_path)
    report = render_report(rows, report_date)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(report)
    print(f"Wrote report to {out_path}")


if __name__ == "__main__":
    main()
