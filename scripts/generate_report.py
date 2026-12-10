#!/usr/bin/env python3
"""
Generates the Storm Creek daily OCR accuracy/error report from a CSV export
of the "Live Orders" sheet in the tracker spreadsheet:
https://docs.google.com/spreadsheets/d/1SGFQmGZ59tKD4tdWKG3o1acZsZtZM85kN3sbUKUSGH4

Usage:
    python3 generate_report.py <live_orders.csv> <output_report.md> [YYYY-MM-DD]

The optional date is the "report day" (defaults to the latest logged date).
Required columns: Date, Processed By, Distributor, AX Comments, Issue related.
Optional: Secondary Cat for OCR Issue, PO Number.
"""
import csv
import re
import sys
import datetime
from collections import Counter, defaultdict

ACCURATE = "Accurate Orders"
OCR_CATS = ("OCR Issue", "OCR / Email Format")      # system-attributable (ours to fix)
OTHER_CATS = ("PO Issue", "Storm Creek Issue")       # PO/client-data driven
ISSUE_CATS = OCR_CATS + OTHER_CATS + ("Unclassified",)

# Ordered: first match wins for the "primary theme"; all matches counted for themes.
THEME_BUCKETS = [
    ("RG / STC / AIM", r"\bSTC\b|state to credit|reporting group|\bRG\b|\bAIM\b|facilis"),
    ("Account Number / Shipper #", r"account|acct|shipper n|shipper #|shipping account"),
    ("Order Type", r"order type"),
    ("PO Total / Price", r"po total|\bprice\b|pricing"),
    ("PO Number", r"po number|po no|po#|po #"),
    ("Part ID / Product Code / Line", r"part id|product id|product code|product number|part number|\bsku\b|line ?/ ?part|line item"),
    ("Color", r"colou?r"),
    ("Size", r"\bsize\b|\bxlt\b|\blt\b|tall"),
    ("Quantity", r"\bqty\b|quantity"),
    ("Ship Method", r"ship(ping)? method|carrier|\bground\b|pick ?up|\bups\b|fedex"),
    ("Ship To / Address / Ship Name", r"ship ?to|address|secondline|second line|line ?2|drop ?ship|split ship|ship reference|ship name"),
    ("Company Name", r"company name"),
    ("PO Contact / Email", r"po contact|po mail|contact email|email"),
    ("Catalog / PPC Availability", r"ppc|catalog|not available"),
]


def parse_date(s):
    try:
        m, d, y = s.strip().split("/")
        return datetime.date(int(y), int(m), int(d))
    except ValueError:
        return None


def classify(r):
    cat = r["Issue related"].strip()
    if cat:
        return cat
    return ACCURATE if re.match(r"\s*all ?ok", r["AX Comments"], re.I) else "Unclassified"


def load_rows(path):
    rows = []
    for r in csv.DictReader(open(path, newline="", encoding="utf-8")):
        d = parse_date(r.get("Date", ""))
        if not d:
            continue
        r["_date"] = d
        r["_cat"] = classify(r)
        r["_text"] = (r.get("Secondary Cat for OCR Issue", "") + " " + r["AX Comments"]).strip()
        r["_themes"] = [n for n, p in THEME_BUCKETS if re.search(p, r["_text"], re.I)] or ["Other / Unspecified"]
        rows.append(r)
    return rows


def stats(recs):
    n = len(recs)
    c = Counter(r["_cat"] for r in recs)
    acc = c[ACCURATE]
    ocr = sum(c[k] for k in OCR_CATS)
    return dict(n=n, acc=acc, ocr=ocr, po=c["PO Issue"], sc=c["Storm Creek Issue"],
                unc=c["Unclassified"],
                acc_pct=acc / n * 100 if n else 0.0,
                ocr_acc_pct=(n - ocr) / n * 100 if n else 0.0)


def pct(x):
    return f"{x:.1f}%"


def delta(a, b):
    d = a - b
    arrow = "▲" if d > 0.05 else ("▼" if d < -0.05 else "■")
    return f"{arrow} {d:+.1f} pts"


def render(rows, report_day):
    by_date = defaultdict(list)
    for r in rows:
        by_date[r["_date"]].append(r)
    dates = sorted(by_date)
    if report_day not in by_date:
        report_day = max(d for d in dates if d <= report_day) if any(d <= report_day for d in dates) else dates[-1]
    idx = dates.index(report_day)
    day = by_date[report_day]
    prev7 = [r for d in dates[max(0, idx - 7):idx] for r in by_date[d]]
    last7 = [r for d in dates[max(0, idx - 6):idx + 1] for r in by_date[d]]
    prior7 = [r for d in dates[max(0, idx - 13):max(0, idx - 6)] for r in by_date[d]]
    window = [r for d in dates[:idx + 1] for r in by_date[d]]

    sd, s7, sp7, sl7, sw = stats(day), stats(prev7), stats(prior7), stats(last7), stats(window)
    L = []
    a = L.append
    a(f"# Storm Creek OCR Daily Report — {report_day} (generated {datetime.date.today()})")
    a("")
    a(f"Source: Live Orders sheet. Report day = latest logged day ({report_day}); "
      f"history window {dates[0]} → {report_day} ({sw['n']} orders, {idx + 1} working days).")
    a("")
    a("**Definitions:** *Order accuracy* = orders marked `Accurate Orders` (or `All Ok`) ÷ all orders. "
      "*OCR accuracy* = orders with **no** `OCR Issue` / `OCR / Email Format` ÷ all orders "
      "(this is the part dev can fix; PO Issue and Storm Creek Issue are PO/client-data driven).")
    a("")

    # Headline
    a("## Headline")
    a("")
    a("| Metric | Report day | Prior 7 days | Change | 7-day trend (this wk vs prev wk) | Full window |")
    a("|---|---|---|---|---|---|")
    a(f"| Orders | {sd['n']} | {s7['n']} | | | {sw['n']} |")
    a(f"| Order accuracy | **{pct(sd['acc_pct'])}** | {pct(s7['acc_pct'])} | {delta(sd['acc_pct'], s7['acc_pct'])} | "
      f"{pct(sl7['acc_pct'])} vs {pct(sp7['acc_pct'])} ({delta(sl7['acc_pct'], sp7['acc_pct'])}) | {pct(sw['acc_pct'])} |")
    a(f"| OCR accuracy | **{pct(sd['ocr_acc_pct'])}** | {pct(s7['ocr_acc_pct'])} | {delta(sd['ocr_acc_pct'], s7['ocr_acc_pct'])} | "
      f"{pct(sl7['ocr_acc_pct'])} vs {pct(sp7['ocr_acc_pct'])} ({delta(sl7['ocr_acc_pct'], sp7['ocr_acc_pct'])}) | {pct(sw['ocr_acc_pct'])} |")
    a(f"| OCR errors | {sd['ocr']} | {s7['ocr']} | | | {sw['ocr']} |")
    a(f"| PO issues | {sd['po']} | {s7['po']} | | | {sw['po']} |")
    a(f"| Storm Creek issues | {sd['sc']} | {s7['sc']} | | | {sw['sc']} |")
    a(f"| Unclassified (no category) | {sd['unc']} | {s7['unc']} | | | {sw['unc']} |")
    a("")

    # Error categories: report day vs last 7 vs prior 7
    def theme_counts(recs, cats):
        c = Counter()
        for r in recs:
            if r["_cat"] in cats:
                c.update(r["_themes"])
        return c

    td, tl7, tp7, tw = (theme_counts(x, OCR_CATS) for x in (day, last7, prior7, window))
    a("## OCR error categories (what to fix)")
    a("")
    a("Counts of OCR-attributable orders by field (one order can hit several fields). "
      "Rate = per 100 orders, so days with different volumes compare fairly.")
    a("")
    a("| Field | Report day | Last 7 days | Prev 7 days | Rate last7 vs prev7 (/100 orders) | Full window |")
    a("|---|---|---|---|---|---|")
    keys = sorted(set(tw) | set(td), key=lambda k: (-tl7[k], -tw[k]))
    for k in keys:
        r_l = tl7[k] / sl7["n"] * 100 if sl7["n"] else 0
        r_p = tp7[k] / sp7["n"] * 100 if sp7["n"] else 0
        flag = " ⚠️" if r_l > r_p * 1.25 and tl7[k] >= 5 else ""
        a(f"| {k} | {td[k]} | {tl7[k]} | {tp7[k]} | {r_l:.2f} vs {r_p:.2f}{flag} | {tw[k]} |")
    a("")
    a("⚠️ = rate up more than 25% week over week (with at least 5 cases).")
    a("")

    po_t = theme_counts(last7, OTHER_CATS)
    a("### PO / client-side issues, last 7 days (context, not OCR defects)")
    a("")
    a(", ".join(f"{k}: {v}" for k, v in po_t.most_common(8)) or "None")
    a("")

    # Distributors
    def dist_table(recs):
        g = defaultdict(list)
        for r in recs:
            if r["Distributor"].strip():
                g[r["Distributor"].strip()].append(r)
        return g

    g_l7, g_p7, g_w = dist_table(last7), dist_table(prior7), dist_table(window)
    a("## Accounts (distributors): trend")
    a("")
    a("### Worst OCR accuracy, last 7 days (5+ orders)")
    a("")
    a("| Distributor | Orders (7d) | OCR errs (7d) | OCR acc 7d | OCR acc prev 7d | Full window OCR acc (orders) | Top fields (7d) |")
    a("|---|---|---|---|---|---|---|")
    rows_d = []
    for dname, recs in g_l7.items():
        if len(recs) < 5:
            continue
        s = stats(recs)
        if s["ocr"] == 0:
            continue
        rows_d.append((s["ocr_acc_pct"], -s["ocr"], dname, s, recs))
    rows_d.sort()
    for _, _, dname, s, recs in rows_d[:12]:
        sp = stats(g_p7.get(dname, []))
        sw_d = stats(g_w[dname])
        top = theme_counts(recs, OCR_CATS).most_common(2)
        a(f"| {dname} | {s['n']} | {s['ocr']} | {pct(s['ocr_acc_pct'])} | "
          f"{pct(sp['ocr_acc_pct']) if sp['n'] else '—'} | {pct(sw_d['ocr_acc_pct'])} ({sw_d['n']}) | "
          f"{', '.join(f'{k} ({v})' for k, v in top)} |")
    a("")

    a("### Chronic problem accounts (full window, 30+ orders, worst OCR accuracy)")
    a("")
    a("| Distributor | Orders | OCR errs | OCR acc | Order acc | Dominant OCR fields |")
    a("|---|---|---|---|---|---|")
    chron = []
    for dname, recs in g_w.items():
        if len(recs) >= 30:
            chron.append((stats(recs)["ocr_acc_pct"], dname, recs))
    chron.sort()
    for _, dname, recs in chron[:12]:
        s = stats(recs)
        top = theme_counts(recs, OCR_CATS).most_common(3)
        a(f"| {dname} | {s['n']} | {s['ocr']} | {pct(s['ocr_acc_pct'])} | {pct(s['acc_pct'])} | "
          f"{', '.join(f'{k} ({v})' for k, v in top)} |")
    a("")

    # Improving / worsening accounts
    movers = []
    for dname in set(g_l7) & set(g_p7):
        a7, p7 = g_l7[dname], g_p7[dname]
        if len(a7) >= 5 and len(p7) >= 5:
            movers.append((stats(a7)["ocr_acc_pct"] - stats(p7)["ocr_acc_pct"], dname, len(a7), len(p7)))
    movers.sort()
    worse = [m for m in movers if m[0] < -5][:5]
    better = [m for m in reversed(movers) if m[0] > 5][:5]
    a("### Week-over-week movers (5+ orders in both weeks)")
    a("")
    a("- **Getting worse:** " + ("; ".join(f"{d} ({x:+.1f} pts)" for x, d, _, _ in worse) or "none"))
    a("- **Improving:** " + ("; ".join(f"{d} ({x:+.1f} pts)" for x, d, _, _ in better) or "none"))
    a("")

    # Daily trend (last 15 working days) + weekly
    a("## Daily trend (last 15 working days)")
    a("")
    a("| Date | Orders | Order acc | OCR acc | OCR | PO | SC | Unclass. |")
    a("|---|---|---|---|---|---|---|---|")
    for d in dates[max(0, idx - 14):idx + 1]:
        s = stats(by_date[d])
        a(f"| {d} | {s['n']} | {pct(s['acc_pct'])} | {pct(s['ocr_acc_pct'])} | {s['ocr']} | {s['po']} | {s['sc']} | {s['unc']} |")
    a("")
    a("## Weekly trend (full window)")
    a("")
    a("| Week of | Orders | Order acc | OCR acc | OCR errs |")
    a("|---|---|---|---|---|")
    wk = defaultdict(list)
    for r in window:
        wk[r["_date"] - datetime.timedelta(days=r["_date"].weekday())].append(r)
    for w in sorted(wk):
        s = stats(wk[w])
        a(f"| {w} | {s['n']} | {pct(s['acc_pct'])} | {pct(s['ocr_acc_pct'])} | {s['ocr']} |")
    a("")

    # Associates (report day + 7d) — reviewer volume / flag rate
    a("## Reviewers (last 7 days)")
    a("")
    a("Shown for context on review volume and flag rates. A high flag rate can mean a reviewer is more thorough, so it isn't a quality score.")
    a("")
    a("| Processed By | Orders (7d) | Flagged OCR | OCR flag rate | Unclassified |")
    a("|---|---|---|---|---|")
    ga = defaultdict(list)
    for r in last7:
        if r["Processed By"].strip():
            ga[r["Processed By"].strip()].append(r)
    for name, recs in sorted(ga.items(), key=lambda kv: -len(kv[1])):
        s = stats(recs)
        a(f"| {name} | {s['n']} | {s['ocr']} | {pct(100 - s['ocr_acc_pct'])} | {s['unc']} |")
    a("")

    # Report-day detail
    a(f"## Report-day detail: every flagged order on {report_day}")
    a("")
    a("| Distributor | PO # | Category | Fields | Reviewer comment |")
    a("|---|---|---|---|---|")
    order = {c: i for i, c in enumerate(ISSUE_CATS)}
    for r in sorted((r for r in day if r["_cat"] != ACCURATE), key=lambda r: order.get(r["_cat"], 9)):
        com = re.sub(r"\s+", " ", r["AX Comments"]).replace("|", "/").strip()
        if len(com) > 220:
            com = com[:217] + "..."
        a(f"| {r['Distributor'].strip()} | {r.get('PO Number', '').strip()} | {r['_cat']} | "
          f"{', '.join(r['_themes'])} | {com} |")
    a("")
    return "\n".join(L), report_day


def main():
    if len(sys.argv) not in (3, 4):
        print(__doc__)
        sys.exit(1)
    rows = load_rows(sys.argv[1])
    if not rows:
        sys.exit("No dated rows found in CSV")
    day = datetime.date.fromisoformat(sys.argv[3]) if len(sys.argv) == 4 else max(r["_date"] for r in rows)
    report, used = render(rows, day)
    with open(sys.argv[2], "w", encoding="utf-8") as f:
        f.write(report)
    print(f"Wrote report for {used} to {sys.argv[2]}")


if __name__ == "__main__":
    main()
