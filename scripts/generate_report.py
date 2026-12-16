#!/usr/bin/env python3
"""
Generates the Storm Creek daily OCR accuracy/error report from a CSV export
of the "Live Orders" sheet in the tracker spreadsheet:
https://docs.google.com/spreadsheets/d/1SGFQmGZ59tKD4tdWKG3o1acZsZtZM85kN3sbUKUSGH4

Usage:
    python3 generate_report.py <live_orders.csv> <output_report.md> [run_date YYYY-MM-DD]

Required columns: Date, Week#, Processed By, Order Status, PO Number,
Distributor, AX Comments, Issue related.
Optional columns used when present: Secondary Cat for OCR Issue,
"Distributor wise ", Status, Dev Notes.

Row handling:
- Rows with an empty "Issue related" are not reviewed yet (placeholder rows,
  duplicates, rejected POs) and are excluded from accuracy math.
- The report day is the latest date that has at least one reviewed row.
  Later dates that only have placeholder rows are noted as "in progress".
- Overall accuracy = Accurate Orders / reviewed orders.
- System (OCR/logic) accuracy = 1 - (OCR Issue + OCR / Email Format) / reviewed.
  PO Issue (customer PO missing/ambiguous data) and Storm Creek Issue (client
  setup) are tracked separately because they are not extraction defects.
"""
import csv
import re
import sys
import datetime
from collections import Counter, defaultdict

ACCURATE = "accurate orders"
SYSTEM_CATS = {"ocr issue", "ocr / email format"}
CAT_LABELS = {
    "accurate orders": "Accurate Orders",
    "ocr issue": "OCR Issue",
    "ocr / email format": "OCR / Email Format",
    "po issue": "PO Issue",
    "storm creek issue": "Storm Creek Issue",
}

# Recurring error themes, matched against AX Comments. Order matters only for
# display; a row may hit several themes.
THEME_BUCKETS = {
    "Account Number / Shipping Acct": r"account number|acct|account id|account no",
    "Ship To / Address / Pickup": r"ship ?to|shipping address|address|secondline|second line|pick ?up",
    "Color": r"\bcolou?r\b",
    "Size": r"\bsize\b|\b[2-6]?x+l\b|\bosfa\b",
    "Product / Part ID / Line": r"product id|part id|\bsku\b|item|style|line",
    "Ship Method / Carrier": r"ship(ping)? method|carrier|\bups\b|\busps\b|fedex|ground",
    "Order Type": r"order type",
    "PO Total / Pricing / FF": r"po total|pricing|price|\bff\b",
    "STC / Reporting Group (AIM)": r"\bSTC\b|state to credit|reporting group|\bRG\b|\bAIM\b|facilis",
    "PO Number": r"po number|po#|po #",
    "PO Contact / Email": r"po contact|po mail|contact email|email",
    "Quantity": r"\bqty\b|quantity",
    "Company Name": r"company name",
    "In-hands / Ship Date": r"in ?hands?|ship date|due date",
}


def parse_date(s):
    try:
        m, d, y = s.strip().split("/")
        return datetime.date(int(y), int(m), int(d))
    except ValueError:
        return None


def norm(s):
    return re.sub(r"\s+", " ", (s or "").strip())


def load_rows(csv_path):
    with open(csv_path, newline="", encoding="utf-8") as fh:
        raw = list(csv.DictReader(fh))
    rows, pending = [], Counter()
    for r in raw:
        d = parse_date(r.get("Date", ""))
        if not d:
            continue
        r["_date"] = d
        cat = norm(r.get("Issue related")).lower()
        r["_cat"] = cat
        r["_dist"] = norm(r.get("Distributor")) or "(blank)"
        r["_sec"] = norm(r.get("Secondary Cat for OCR Issue")).title()
        r["_dw"] = norm(r.get("Distributor wise ") or r.get("Distributor wise"))
        if cat:
            rows.append(r)
        else:
            pending[d] += 1
    return rows, pending


def pct(n, d):
    return n / d * 100 if d else 0.0


def stats(recs):
    total = len(recs)
    acc = sum(1 for r in recs if r["_cat"] == ACCURATE)
    sysd = sum(1 for r in recs if r["_cat"] in SYSTEM_CATS)
    po = sum(1 for r in recs if r["_cat"] == "po issue")
    sc = sum(1 for r in recs if r["_cat"] == "storm creek issue")
    return dict(total=total, acc=acc, sys=sysd, po=po, sc=sc,
                acc_pct=pct(acc, total), sys_pct=100 - pct(sysd, total))


def themes(recs):
    c = Counter()
    for r in recs:
        txt = r.get("AX Comments", "")
        for name, pat in THEME_BUCKETS.items():
            if re.search(pat, txt, re.IGNORECASE):
                c[name] += 1
    return c


def fmt_delta(x):
    return f"{x:+.1f} pts"


def arrow(x, tol=1.0):
    if x > tol:
        return "▲"
    if x < -tol:
        return "▼"
    return "■"


def render_report(rows, pending, run_date):
    by_date = defaultdict(list)
    for r in rows:
        by_date[r["_date"]].append(r)
    dates = sorted(by_date)
    day = dates[-1]
    prev_day = dates[-2] if len(dates) > 1 else None
    last7 = dates[-7:]
    prior7 = dates[-14:-7]
    last30 = dates[-30:]

    D = by_date[day]
    sD = stats(D)
    sP = stats(by_date[prev_day]) if prev_day else None
    s7 = stats([r for d in last7 for r in by_date[d]])
    sP7 = stats([r for d in prior7 for r in by_date[d]]) if prior7 else None
    s30 = stats([r for d in last30 for r in by_date[d]])
    sAll = stats(rows)

    L = []
    L.append(f"# Storm Creek OCR Daily Report — {day.isoformat()}")
    L.append("")
    L.append(f"_Generated {run_date}. Source: Live Orders sheet — {len(rows)} reviewed orders "
             f"from {dates[0]} to {day} ({len(dates)} working days)._")
    inprog = sorted(d for d in pending if d > day)
    if inprog:
        L.append(f"_Not yet reviewed (placeholder rows only, excluded): "
                 + ", ".join(f"{d} ({pending[d]} rows)" for d in inprog) + "._")
    L.append("")

    # ---------------- Headline
    L.append("## 1. Headline")
    L.append("")
    L.append("| Metric | " + f"{day} | Prev day ({prev_day}) | Last 7 days | Prior 7 days | Last 30 days | All time |")
    L.append("|---|---|---|---|---|---|---|")
    def row(label, key, fmt):
        cells = [fmt(s[key]) if s else "—" for s in (sD, sP, s7, sP7, s30, sAll)]
        L.append(f"| {label} | " + " | ".join(cells) + " |")
    row("Reviewed orders", "total", lambda v: f"{v}")
    row("**Overall accuracy**", "acc_pct", lambda v: f"**{v:.1f}%**")
    row("System (OCR/logic) accuracy", "sys_pct", lambda v: f"{v:.1f}%")
    row("OCR issues", "sys", lambda v: f"{v}")
    row("PO issues (customer PO)", "po", lambda v: f"{v}")
    row("Storm Creek issues", "sc", lambda v: f"{v}")
    L.append("")
    bullets = []
    if sP:
        dd = sD["acc_pct"] - sP["acc_pct"]
        bullets.append(f"{arrow(dd)} Day-over-day overall accuracy: {fmt_delta(dd)}; "
                       f"system accuracy {fmt_delta(sD['sys_pct'] - sP['sys_pct'])}.")
    d7 = sD["acc_pct"] - s7["acc_pct"]
    bullets.append(f"{arrow(d7)} vs 7-day average: {fmt_delta(d7)} overall.")
    if sP7:
        w = s7["acc_pct"] - sP7["acc_pct"]
        ws = s7["sys_pct"] - sP7["sys_pct"]
        bullets.append(f"{arrow(w)} Week-over-week (last 7 vs prior 7 working days): {fmt_delta(w)} overall, "
                       f"{fmt_delta(ws)} system accuracy.")
    flagged = sD["total"] - sD["acc"]
    if flagged:
        bullets.append(f"Of {flagged} flagged orders on {day}: {sD['sys']} are OCR/logic defects you can fix, "
                       f"{sD['po']} are PO-side gaps, {sD['sc']} are Storm Creek setup.")
    for b in bullets:
        L.append(f"- {b}")
    L.append("")

    # ---------------- Daily trend
    L.append("## 2. Daily trend (last 15 working days)")
    L.append("")
    L.append("| Date | Orders | Accurate | Overall % | System % | OCR | PO | Storm Creek |")
    L.append("|---|---|---|---|---|---|---|---|")
    for d in dates[-15:]:
        s = stats(by_date[d])
        L.append(f"| {d} | {s['total']} | {s['acc']} | {s['acc_pct']:.1f}% | {s['sys_pct']:.1f}% | "
                 f"{s['sys']} | {s['po']} | {s['sc']} |")
    L.append("")

    # ---------------- Weekly / monthly trend
    L.append("## 3. Weekly trend")
    L.append("")
    by_week = defaultdict(list)
    for r in rows:
        iso = r["_date"].isocalendar()
        by_week[(iso[0], iso[1])].append(r)
    L.append("| Week (starting) | Orders | Overall % | System % | OCR | PO |")
    L.append("|---|---|---|---|---|---|")
    for wk in sorted(by_week):
        s = stats(by_week[wk])
        start = datetime.date.fromisocalendar(wk[0], wk[1], 1)
        L.append(f"| W{wk[1]} ({start}) | {s['total']} | {s['acc_pct']:.1f}% | {s['sys_pct']:.1f}% | "
                 f"{s['sys']} | {s['po']} |")
    L.append("")

    # ---------------- Error categorization
    L.append("## 4. Error categorization")
    L.append("")
    fl7 = [r for d in last7 for r in by_date[d] if r["_cat"] != ACCURATE]
    flP7 = [r for d in prior7 for r in by_date[d] if r["_cat"] != ACCURATE]
    flD = [r for r in D if r["_cat"] != ACCURATE]
    sys7 = [r for r in fl7 if r["_cat"] in SYSTEM_CATS]
    sysP7 = [r for r in flP7 if r["_cat"] in SYSTEM_CATS]
    sysD = [r for r in flD if r["_cat"] in SYSTEM_CATS]

    L.append("### 4a. Themes in OCR/logic defects (what to fix)")
    L.append("")
    L.append("Matched on reviewer comments; one order can hit more than one theme.")
    L.append("")
    tD, t7, tP7 = themes(sysD), themes(sys7), themes(sysP7)
    L.append(f"| Theme | {day} | Last 7 days | Prior 7 days | Trend |")
    L.append("|---|---|---|---|---|")
    for name, _ in (t7 + tP7 + tD).most_common():
        a, b = t7[name], tP7[name]
        tr = "▲ worse" if a > b else ("▼ better" if a < b else "■ flat")
        L.append(f"| {name} | {tD[name]} | {a} | {b} | {tr} |")
    L.append("")

    L.append("### 4b. Themes in PO-side issues (customer PO gaps — process/rules, not OCR)")
    L.append("")
    pD = themes([r for r in flD if r["_cat"] == "po issue"])
    p7 = themes([r for r in fl7 if r["_cat"] == "po issue"])
    L.append(f"| Theme | {day} | Last 7 days |")
    L.append("|---|---|---|")
    for name, c in p7.most_common(8):
        L.append(f"| {name} | {pD[name]} | {c} |")
    L.append("")

    secs = Counter(r["_sec"] for r in rows
                   if r["_sec"] and r["_sec"].lower() != "accurate orders" and r["_cat"] != ACCURATE)
    if secs:
        L.append("### 4c. Reviewer-tagged secondary category (all time, where filled)")
        L.append("")
        L.append("| Secondary category | Orders |")
        L.append("|---|---|")
        for k, v in secs.most_common(12):
            L.append(f"| {k} | {v} |")
        L.append("")

    # ---------------- Accounts
    L.append("## 5. Accounts / distributors")
    L.append("")
    def dist_stats(dates_sel):
        m = defaultdict(list)
        for d in dates_sel:
            for r in by_date[d]:
                m[r["_dist"]].append(r)
        return m
    m7, mP7, m30 = dist_stats(last7), dist_stats(prior7), dist_stats(last30)

    L.append("### 5a. Worst accounts — last 7 working days (min 5 orders)")
    L.append("")
    L.append("| Distributor | Orders | Overall % | OCR defects | PO issues | Prior 7d % | Change |")
    L.append("|---|---|---|---|---|---|---|")
    cand = []
    for k, recs in m7.items():
        if len(recs) < 5 or k == "(blank)":
            continue
        s = stats(recs)
        sp = stats(mP7[k]) if len(mP7.get(k, [])) >= 3 else None
        cand.append((s["acc_pct"], -s["total"], k, s, sp))
    cand.sort()
    for _, _, k, s, sp in cand[:12]:
        ch = f"{arrow(s['acc_pct'] - sp['acc_pct'])} {fmt_delta(s['acc_pct'] - sp['acc_pct'])}" if sp else "new/low vol"
        L.append(f"| {k} | {s['total']} | {s['acc_pct']:.1f}% | {s['sys']} | {s['po']} | "
                 f"{(f'{sp['acc_pct']:.1f}%') if sp else '—'} | {ch} |")
    L.append("")

    L.append("### 5b. Repeat offenders — OCR defects on 3+ different days in the last 30 working days")
    L.append("")
    rep = []
    for k, recs in m30.items():
        if k == "(blank)":
            continue
        sysr = [r for r in recs if r["_cat"] in SYSTEM_CATS]
        days = {r["_date"] for r in sysr}
        if len(days) >= 3:
            top = themes(sysr).most_common(2)
            rep.append((len(sysr), len(days), k, len(recs), top, max(days)))
    rep.sort(reverse=True)
    if rep:
        L.append("| Distributor | OCR defects | Days hit | Orders (30d) | Main themes | Last seen |")
        L.append("|---|---|---|---|---|---|")
        for n, nd, k, tot, top, last in rep[:12]:
            th = ", ".join(f"{a} ({b})" for a, b in top) or "—"
            L.append(f"| {k} | {n} | {nd} | {tot} | {th} | {last} |")
    else:
        L.append("None.")
    L.append("")

    L.append("### 5c. Most improved / most declined accounts (last 7 vs prior 7 days, min 5 orders each)")
    L.append("")
    moves = []
    for k in m7:
        if k == "(blank)" or len(m7[k]) < 5 or len(mP7.get(k, [])) < 5:
            continue
        a, b = stats(m7[k]), stats(mP7[k])
        moves.append((a["acc_pct"] - b["acc_pct"], k, a, b))
    moves.sort()
    if moves:
        L.append("| Distributor | Prior 7d | Last 7d | Change |")
        L.append("|---|---|---|---|")
        shown = moves[:5] + [m for m in moves[-5:][::-1] if m not in moves[:5]]
        for dlt, k, a, b in shown:
            L.append(f"| {k} | {b['acc_pct']:.1f}% ({b['total']}) | {a['acc_pct']:.1f}% ({a['total']}) | "
                     f"{arrow(dlt)} {fmt_delta(dlt)} |")
    else:
        L.append("Not enough overlapping volume.")
    L.append("")

    # ---------------- Associates
    L.append("## 6. Reviewer/associate view")
    L.append("")
    L.append(f"| Processed By | {day} orders | {day} overall % | Last 7d orders | Last 7d overall % | Last 7d system % |")
    L.append("|---|---|---|---|---|---|")
    a7 = defaultdict(list)
    for d in last7:
        for r in by_date[d]:
            a7[norm(r.get("Processed By")) or "(blank)"].append(r)
    aD = defaultdict(list)
    for r in D:
        aD[norm(r.get("Processed By")) or "(blank)"].append(r)
    for k in sorted(a7, key=lambda x: -len(a7[x])):
        s7a = stats(a7[k])
        sda = stats(aD[k]) if aD.get(k) else None
        L.append(f"| {k} | {sda['total'] if sda else 0} | {f'{sda['acc_pct']:.1f}%' if sda else '—'} | "
                 f"{s7a['total']} | {s7a['acc_pct']:.1f}% | {s7a['sys_pct']:.1f}% |")
    L.append("")
    L.append("_Accuracy here reflects the orders each associate reviewed, not their own error rate._")
    L.append("")

    # ---------------- Where improvement is needed
    L.append("## 7. Where improvement is needed (action list)")
    L.append("")
    acts = []
    for name, c in t7.most_common(4):
        if c == 0:
            continue
        trend = t7[name] - tP7[name]
        acts.append(f"**{name}** — {c} OCR/logic defects in last 7 days "
                    f"({'up' if trend > 0 else 'down' if trend < 0 else 'flat'} {abs(trend)} vs prior week).")
    for n, nd, k, tot, top, last in rep[:3]:
        th = top[0][0] if top else "mixed"
        acts.append(f"**{k}** — recurring OCR defects ({n} across {nd} days in 30d, mostly {th}); "
                    f"candidate for account-specific fine-tuning/prompt rules.")
    po_top = p7.most_common(2)
    if po_top:
        acts.append("**PO-side gaps** — " + ", ".join(f"{a} ({b})" for a, b in po_top) +
                    " in last 7 days; consider default rules (e.g., fallback address/size/color mapping) so these stop needing manual review.")
    for i, a in enumerate(acts, 1):
        L.append(f"{i}. {a}")
    L.append("")

    # ---------------- Report-day detail
    L.append(f"## 8. Flagged orders on {day}")
    L.append("")
    L.append("| PO Number | Distributor | Category | Reviewer comment |")
    L.append("|---|---|---|---|")
    order = {c: i for i, c in enumerate(["ocr issue", "ocr / email format", "po issue", "storm creek issue"])}
    for r in sorted(flD, key=lambda r: (order.get(r["_cat"], 9), r["_dist"])):
        cm = norm(r.get("AX Comments")).replace("|", "/")
        L.append(f"| {norm(r.get('PO Number'))} | {r['_dist']} | {CAT_LABELS.get(r['_cat'], r['_cat'])} | {cm} |")
    L.append("")
    return "\n".join(L), dict(day=day, sD=sD, sP=sP, s7=s7, sP7=sP7, t7=t7, rep=rep, flD=flD)


def main():
    if len(sys.argv) not in (3, 4):
        print(__doc__)
        sys.exit(1)
    csv_path, out_path = sys.argv[1], sys.argv[2]
    run_date = sys.argv[3] if len(sys.argv) == 4 else datetime.date.today().isoformat()
    rows, pending = load_rows(csv_path)
    report, _ = render_report(rows, pending, run_date)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(report)
    print(f"Wrote report to {out_path}")


if __name__ == "__main__":
    main()
