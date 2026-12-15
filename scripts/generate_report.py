#!/usr/bin/env python3
"""
Generates the Storm Creek daily OCR accuracy/error report from a CSV export
of the "Live Orders" sheet in the tracker spreadsheet:
https://docs.google.com/spreadsheets/d/1SGFQmGZ59tKD4tdWKG3o1acZsZtZM85kN3sbUKUSGH4

Usage:
    python3 generate_report.py <live_orders.csv> <output_report.md> [YYYY-MM-DD]

The optional date is the run date (defaults to today). The report focuses on the
latest logged day on or before the run date, with trend context around it.

Required CSV columns (others are ignored):
Date, Week#, Processed By, Order Status, PO Number, Distributor, AX Comments,
Issue related

Metric definitions
- Reviewed order: a row with a non-blank "Issue related" value.
- Order accuracy: "Accurate Orders" / reviewed orders. Anything flagged
  (OCR, PO, Storm Creek) counts against it.
- OCR accuracy: 1 - (OCR-attributable / reviewed). OCR-attributable means
  "OCR Issue" or "OCR / Email Format" -- the errors the OCR pipeline owns.
  PO Issues (bad info on the customer PO) and Storm Creek Issues (setup on the
  client side) are excluded because they are not fixable in the OCR logic.
"""
import csv
import datetime
import re
import sys
from collections import Counter, defaultdict

ACCURATE = "Accurate Orders"
OCR_CATS = ("OCR Issue", "OCR / Email Format")

# Error themes, matched against "AX Comments". An order can hit several.
THEMES = [
    ("Line / Part ID / Product", r"(?<!address )\bline\b|part ?id|product|\bsku\b|\bitem|\b\d{4}s?\b.*captur"),
    ("Ship To / Address", r"ship ?to|shipping address|address|second ?line|attention|\battn\b|\bzip\b|\bstate\b|\bcity\b"),
    ("Account Number / Shipping ID", r"account|\bacct|shipper|shipping id|\bff\b"),
    ("Reporting Group (RG/AIM)", r"reporting group|\bRG\b|\bAIM\b|facilis"),
    ("PO Number", r"po ?(number|nuber|no\b|#)"),
    ("STC (State To Credit)", r"\bSTC\b|state to credit"),
    ("Ship Method", r"ship(ping)? method|carrier|ship via|\bups\b|fedex|ground|next day"),
    ("Color / Size", r"colou?r|\bsize|jet|gray|grey|\bblk\b|\bjt\b"),
    ("Order Type / PSST", r"order type|sample|psst"),
    ("PO Contact Email", r"contact|e-?mail|po mail"),
    ("Quantity", r"\bqty\b|quantity"),
    ("Company Name", r"company"),
    ("Dates (ship / in-hands)", r"in ?hands?|ship ?date|due date|\bdate\b"),
    ("Pricing / PO Total", r"po total|price|cost|amount"),
    ("Unwanted text captured", r"unnecessary|unesseary|unneccessary|ref:"),
]


def parse_date(s):
    m, d, y = s.strip().split("/")
    return datetime.date(int(y), int(m), int(d))


def load_rows(csv_path):
    rows = []
    with open(csv_path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if not (r.get("Date") or "").strip():
                continue
            try:
                r["_date"] = parse_date(r["Date"])
            except ValueError:
                continue
            r["_cat"] = (r.get("Issue related") or "").strip()
            r["_dist"] = re.sub(r"\s+", " ", (r.get("Distributor") or "").strip()) or "(blank)"
            r["_comment"] = (r.get("AX Comments") or "").strip()
            r["_themes"] = [n for n, p in THEMES if re.search(p, r["_comment"], re.I)] or ["Other"]
            rows.append(r)
    return rows


def stats(recs):
    rev = [r for r in recs if r["_cat"]]
    n = len(rev)
    acc = sum(r["_cat"] == ACCURATE for r in rev)
    ocr = sum(r["_cat"] in OCR_CATS for r in rev)
    po = sum(r["_cat"] == "PO Issue" for r in rev)
    sc = sum(r["_cat"] == "Storm Creek Issue" for r in rev)
    return dict(n=n, acc=acc, ocr=ocr, po=po, sc=sc,
                order_pct=acc / n * 100 if n else 0.0,
                ocr_pct=(1 - ocr / n) * 100 if n else 0.0)


def pct(x):
    return f"{x:.1f}%"


def delta(a, b):
    d = a - b
    return f"{'+' if d >= 0 else ''}{d:.1f} pts"


def theme_counts(recs):
    c = Counter()
    for r in recs:
        if r["_cat"] in OCR_CATS:
            c.update(r["_themes"])
    return c


def render(rows, run_date):
    rows = [r for r in rows if r["_date"] <= run_date]
    dates = sorted({r["_date"] for r in rows})
    by_date = defaultdict(list)
    for r in rows:
        by_date[r["_date"]].append(r)

    latest = dates[-1]
    last5 = dates[-5:]
    prev5 = dates[-10:-5]
    last20 = dates[-20:]
    prev20 = dates[-40:-20]
    pick = lambda ds: [r for d in ds for r in by_date[d]]

    s_day = stats(by_date[latest])
    s_5 = stats(pick(last5))
    s_p5 = stats(pick(prev5))
    s_20 = stats(pick(last20))
    s_p20 = stats(pick(prev20))
    s_all = stats(rows)

    L = []
    w = L.append
    w(f"# Storm Creek OCR Daily Report — {run_date}")
    w("")
    w(f"Source: \"Live Orders\" tab, {len(rows)} logged rows from {dates[0]} to {latest}. "
      f"Report day = **{latest}** (latest logged day). \"OCR accuracy\" counts only OCR-owned "
      f"errors (OCR Issue + OCR / Email Format); \"Order accuracy\" counts every flagged order.")
    w("")

    # ---------------- Headline
    w("## Headline")
    w("")
    w("| Window | Reviewed orders | OCR accuracy | Order accuracy | OCR errors | PO issues | Storm Creek issues |")
    w("|---|---|---|---|---|---|---|")
    for label, s in [(f"Report day ({latest})", s_day),
                     (f"Last 5 days ({last5[0]} – {last5[-1]})", s_5),
                     (f"Prior 5 days ({prev5[0]} – {prev5[-1]})" if prev5 else "Prior 5 days", s_p5),
                     (f"Last 20 days", s_20),
                     (f"Prior 20 days", s_p20),
                     ("All time", s_all)]:
        w(f"| {label} | {s['n']} | **{pct(s['ocr_pct'])}** | {pct(s['order_pct'])} | "
          f"{s['ocr']} | {s['po']} | {s['sc']} |")
    w("")
    w(f"- Report day vs last-5-day average: OCR accuracy {delta(s_day['ocr_pct'], s_5['ocr_pct'])}.")
    w(f"- Last 5 days vs prior 5 days: OCR accuracy {delta(s_5['ocr_pct'], s_p5['ocr_pct'])}.")
    w(f"- Last 20 days vs prior 20 days: OCR accuracy {delta(s_20['ocr_pct'], s_p20['ocr_pct'])}, "
      f"order accuracy {delta(s_20['order_pct'], s_p20['order_pct'])}.")
    w("")

    # ---------------- Report-day flagged orders
    w(f"## Flagged orders on {latest}")
    w("")
    flagged = [r for r in by_date[latest] if r["_cat"] and r["_cat"] != ACCURATE]
    flagged.sort(key=lambda r: (r["_cat"] not in OCR_CATS, r["_cat"], r["_dist"]))
    if flagged:
        w("| Category | Distributor | PO Number | Theme(s) | Reviewer comment |")
        w("|---|---|---|---|---|")
        for r in flagged:
            c = r["_comment"].replace("|", "/").replace("\n", " ")
            th = ", ".join(r["_themes"]) if r["_cat"] in OCR_CATS else "—"
            w(f"| {r['_cat']} | {r['_dist']} | {r.get('PO Number', '').strip()} | {th} | {c} |")
    else:
        w("No flagged orders.")
    w("")

    # ---------------- Error categorization
    w("## OCR error categorization (themes from reviewer comments)")
    w("")
    w("Counts are OCR-owned errors only; one order can carry several themes.")
    w("")
    t_day, t_5, t_p5, t_20 = (theme_counts(by_date[latest]), theme_counts(pick(last5)),
                              theme_counts(pick(prev5)), theme_counts(pick(last20)))
    names = sorted(set(t_20) | set(t_5) | set(t_day), key=lambda k: (-t_20[k], -t_5[k]))
    w(f"| Theme | Report day | Last 5 days | Prior 5 days | Change | Last 20 days |")
    w("|---|---|---|---|---|---|")
    for k in names:
        ch = t_5[k] - t_p5[k]
        arrow = "▲" if ch > 0 else ("▼" if ch < 0 else "–")
        w(f"| {k} | {t_day[k]} | {t_5[k]} | {t_p5[k]} | {arrow} {ch:+d} | {t_20[k]} |")
    w("")

    # ---------------- Daily trend
    w("## Daily trend (last 20 logged days)")
    w("")
    w("| Date | Reviewed | OCR accuracy | Order accuracy | OCR | PO | Storm Creek |")
    w("|---|---|---|---|---|---|---|")
    for d in last20:
        s = stats(by_date[d])
        w(f"| {d} | {s['n']} | {pct(s['ocr_pct'])} | {pct(s['order_pct'])} | {s['ocr']} | {s['po']} | {s['sc']} |")
    w("")

    # ---------------- Weekly trend
    w("## Weekly trend")
    w("")
    by_week = defaultdict(list)
    for r in rows:
        iso = r["_date"].isocalendar()
        by_week[(iso[0], iso[1])].append(r)
    w("| Week (Mon) | Reviewed | OCR accuracy | Order accuracy | OCR | PO |")
    w("|---|---|---|---|---|---|")
    for wk in sorted(by_week)[-10:]:
        s = stats(by_week[wk])
        monday = datetime.date.fromisocalendar(wk[0], wk[1], 1)
        w(f"| {monday} | {s['n']} | {pct(s['ocr_pct'])} | {pct(s['order_pct'])} | {s['ocr']} | {s['po']} |")
    w("")

    # ---------------- Account trends
    def dist_table(recs):
        g = defaultdict(list)
        for r in recs:
            g[r["_dist"]].append(r)
        return g

    d20, dp20 = dist_table(pick(last20)), dist_table(pick(prev20))
    acct = []
    for name, recs in d20.items():
        s = stats(recs)
        if s["ocr"] == 0:
            continue
        sp = stats(dp20.get(name, []))
        top = theme_counts(recs).most_common(2)
        acct.append(dict(name=name, s=s, sp=sp, top=top))
    acct.sort(key=lambda a: (-a["s"]["ocr"], a["s"]["ocr_pct"]))
    w("## Accounts driving OCR errors (last 20 days vs prior 20)")
    w("")
    w("| Distributor | Orders | OCR errors | OCR accuracy | Prior 20 days | Change | Top themes |")
    w("|---|---|---|---|---|---|---|")
    for a in acct[:15]:
        s, sp = a["s"], a["sp"]
        prior = f"{pct(sp['ocr_pct'])} ({sp['ocr']}/{sp['n']})" if sp["n"] else "new"
        chg = delta(s["ocr_pct"], sp["ocr_pct"]) if sp["n"] else "—"
        top = ", ".join(f"{k} ({v})" for k, v in a["top"])
        w(f"| {a['name']} | {s['n']} | {s['ocr']} | {pct(s['ocr_pct'])} | {prior} | {chg} | {top} |")
    w("")

    worse = [a for a in acct if a["sp"]["n"] >= 5 and a["s"]["n"] >= 5
             and a["s"]["ocr_pct"] < a["sp"]["ocr_pct"] - 5]
    worse.sort(key=lambda a: a["s"]["ocr_pct"] - a["sp"]["ocr_pct"])
    better = []
    for name, recs in dp20.items():
        sp, s = stats(recs), stats(d20.get(name, []))
        if sp["n"] >= 5 and s["n"] >= 5 and sp["ocr"] >= 3 and s["ocr_pct"] > sp["ocr_pct"] + 5:
            better.append((name, sp, s))
    better.sort(key=lambda x: -(x[2]["ocr_pct"] - x[1]["ocr_pct"]))
    w("### Regressing accounts (≥5 orders both windows, OCR accuracy down >5 pts)")
    w("")
    if worse:
        for a in worse[:10]:
            w(f"- **{a['name']}**: {pct(a['sp']['ocr_pct'])} → {pct(a['s']['ocr_pct'])} "
              f"({a['s']['ocr']} OCR errors / {a['s']['n']} orders)")
    else:
        w("- None.")
    w("")
    w("### Improving accounts (OCR accuracy up >5 pts, had ≥3 errors before)")
    w("")
    if better:
        for name, sp, s in better[:10]:
            w(f"- **{name}**: {pct(sp['ocr_pct'])} → {pct(s['ocr_pct'])} ({s['n']} orders)")
    else:
        w("- None.")
    w("")

    # ---------------- PO issues by account (not OCR, but recurring)
    po_c = Counter(r["_dist"] for r in pick(last20) if r["_cat"] == "PO Issue")
    w("## Recurring PO Issues (customer-side, last 20 days)")
    w("")
    w(", ".join(f"{k} ({v})" for k, v in po_c.most_common(8)) or "None.")
    w("")

    # ---------------- Associates
    w("## Reviewer volume & flag rate (last 5 days)")
    w("")
    w("| Processed By | Reviewed | OCR errors flagged | Order accuracy |")
    w("|---|---|---|---|")
    g = defaultdict(list)
    for r in pick(last5):
        if (r.get("Processed By") or "").strip():
            g[r["Processed By"].strip()].append(r)
    for k, recs in sorted(g.items(), key=lambda kv: -len(kv[1])):
        s = stats(recs)
        w(f"| {k} | {s['n']} | {s['ocr']} | {pct(s['order_pct'])} |")
    w("")

    data = dict(latest=latest, s_day=s_day, s_5=s_5, s_p5=s_p5, s_20=s_20, s_p20=s_p20,
                t_5=t_5, t_p5=t_p5, t_20=t_20, acct=acct, worse=worse, better=better)
    return "\n".join(L), data


def main():
    if len(sys.argv) not in (3, 4):
        print(__doc__)
        sys.exit(1)
    csv_path, out_path = sys.argv[1], sys.argv[2]
    run_date = (datetime.date.fromisoformat(sys.argv[3]) if len(sys.argv) == 4
                else datetime.date.today())
    report, _ = render(load_rows(csv_path), run_date)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(report + "\n")
    print(f"Wrote report to {out_path}")


if __name__ == "__main__":
    main()
