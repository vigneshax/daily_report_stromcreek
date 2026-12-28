#!/usr/bin/env python3
"""Storm Creek daily OCR accuracy report, built from an .xlsx export of the tracker.

Usage: python3 generate_report.py <tracker.xlsx> <output.md> [insights.md]

insights.md (optional) is hand-written analysis inserted under the headline.
The latest logged day is compared with the 20 logged days before it, and
accounts are compared over the last 5 logged days vs the 5 before.

Accuracy     = Accurate Orders / categorised orders
Capture rate = 1 - (OCR Issue + OCR / Email Format) / categorised orders
Rows with no "Issue related" value (rejected, duplicate, pending) are excluded.
"""
import datetime
import re
import sys

import pandas as pd

OCR = ["OCR Issue", "OCR / Email Format"]
# Matched against each numbered clause of "AX Comments"; one order can hit several.
THEMES = {
    "Reporting group (RG)": r"\brg\b|report(ing)? group",
    "Account number": r"account (number|was)|wrong account|incorrect account",
    "Order type": r"order type",
    "Line / part ID / product": r"part ?id|\bline\b|product (id|\d|details)|requested (lh-)?\d{4}|partid",
    "STC": r"\bstc\b",
    "Ship-to / address": r"ship ?to|address",
    "Ship method / shipping acct": r"ship(ping)? ?method|shipping account|next day",
    "PO number": r"po (number|no\b)",
    "PO total": r"po total",
    "Quantity": r"quantity|\bqty\b",
    "Colour / size": r"colou?r|\bsize\b|\d?xl",
    "Company name": r"company name",
}
FALSE_FLAG = r"unn?ecess?ar\w*\s+flag"


def load(path):
    d = pd.read_excel(path, sheet_name="Live Orders", dtype=object)
    d.columns = [str(c).strip() for c in d.columns]
    d = d[d["Date"].notna()].copy()
    d["day"] = pd.to_datetime(d["Date"]).dt.date
    for c in ("Issue related", "AX Comments", "Distributor", "Processed By"):
        d[c] = d[c].where(d[c].notna(), "").astype(str).str.strip()
    d["Allotment"] = d["Allotment"].astype(str)
    d["cat"] = d["Issue related"] != ""
    d["acc"] = d["Issue related"] == "Accurate Orders"
    d["ocr"] = d["Issue related"].isin(OCR)
    return d


def themes(comment):
    hit = set()
    # Drop clauses that only say a correct field was flagged
    for clause in re.split(r"(?:^|[\s.,])\d\s*[.,)]\s*", comment):
        if re.search(FALSE_FLAG, clause, re.I):
            continue
        hit |= {n for n, p in THEMES.items() if re.search(p, clause, re.I)}
    return hit or {"Other"}


def stats(x):
    c = x[x.cat]
    n = len(c)
    return dict(n=n, ok=int(c.acc.sum()), ocr=int(c.ocr.sum()),
                po=int((c["Issue related"] == "PO Issue").sum()),
                sc=int((c["Issue related"] == "Storm Creek Issue").sum()),
                acc=100 * c.acc.sum() / n if n else float("nan"),
                cap=100 * (1 - c.ocr.sum() / n) if n else float("nan"))


def table(head, rows):
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + \
           ["| " + " | ".join(str(v) for v in r) + " |" for r in rows] + [""]


def cell(s, n=170):
    s = re.sub(r"\s+", " ", str(s)).replace("|", "/").strip()
    return s if len(s) <= n else s[:n - 1] + "…"


def theme_counts(x):
    out = {}
    for c in x[x.ocr]["AX Comments"]:
        for t in themes(c):
            out[t] = out.get(t, 0) + 1
    return out


def render(d, insights):
    days = sorted(d.day.unique())
    last, base = days[-1], days[-21:-1]
    t, b = d[d.day == last], d[d.day.isin(base)]
    s, sb = stats(t), stats(b)
    L = [f"# Storm Creek OCR daily report: {datetime.date.today()}", "",
         f"Latest logged day: **{last:%a %d %b %Y}** ({len(t)} orders, "
         f"{len(t) - s['n']} uncategorised). Baseline: the {len(base)} logged days before it.", ""]
    L += table(["", "Latest day", "Baseline", "Change"], [
        ["Accuracy", f"{s['acc']:.1f}% ({s['ok']}/{s['n']})", f"{sb['acc']:.1f}%", f"{s['acc']-sb['acc']:+.1f} pts"],
        ["Capture rate (OCR errors only)", f"{s['cap']:.1f}%", f"{sb['cap']:.1f}%", f"{s['cap']-sb['cap']:+.1f} pts"],
        ["OCR errors", s["ocr"], f"{sb['ocr']/len(base):.1f}/day", ""],
        ["PO issues", s["po"], f"{sb['po']/len(base):.1f}/day", ""],
        ["Storm Creek issues", s["sc"], f"{sb['sc']/len(base):.1f}/day", ""]])
    if insights:
        L += [insights.strip(), ""]

    L += ["## OCR error categories", "",
          "From reviewer comments. One order can count in several categories.", ""]
    tc, bc = theme_counts(t), theme_counts(b)
    L += table(["Category", "Latest day", "Baseline per day", "Baseline total"],
               [[k, tc.get(k, 0), f"{bc.get(k, 0)/len(base):.1f}", bc.get(k, 0)]
                for k in sorted(set(tc) | set(bc), key=lambda k: (-tc.get(k, 0), -bc.get(k, 0)))])

    L += ["## Accuracy by batch (allotment), latest day", ""]
    L += table(["Allotment", "Orders", "Accuracy", "OCR errors"],
               [[a, stats(g)["n"], f"{stats(g)['acc']:.1f}%", stats(g)["ocr"]] for a, g in t.groupby("Allotment")])

    L += ["## Daily trend, last 15 logged days", ""]
    L += table(["Date", "Orders", "Accuracy", "Capture rate", "OCR", "PO", "Storm Creek"],
               [[f"{x:%a %d %b}", q["n"], f"{q['acc']:.1f}%", f"{q['cap']:.1f}%", q["ocr"], q["po"], q["sc"]]
                for x in days[-15:] for q in [stats(d[d.day == x])]])
    L += ["## Weekly trend, last 8 weeks", ""]
    monday = d.day.map(lambda x: x - datetime.timedelta(x.weekday()))
    L += table(["Week starting", "Days", "Orders", "Accuracy", "Capture rate", "OCR", "PO", "Storm Creek"],
               [[f"{w:%d %b}", g.day.nunique(), q["n"], f"{q['acc']:.1f}%", f"{q['cap']:.1f}%", q["ocr"], q["po"], q["sc"]]
                for w, g in list(d.groupby(monday))[-8:] for q in [stats(g)]])
    L += ["## Monthly trend", ""]
    L += table(["Month", "Orders", "Accuracy", "Capture rate"],
               [[m, q["n"], f"{q['acc']:.1f}%", f"{q['cap']:.1f}%"]
                for m, g in d.groupby(d.day.map(lambda x: f"{x:%Y-%m}")) for q in [stats(g)]])

    new, old = d[d.day.isin(days[-5:])], d[d.day.isin(days[-10:-5])]
    mon = d[d.day.isin(days[-20:])]
    rows = []
    for a, g in mon[mon.Distributor != ""].groupby("Distributor"):
        q = stats(g)
        if q["n"] < 15:
            continue
        n5, o5 = stats(new[new.Distributor == a]), stats(old[old.Distributor == a])
        top = sorted(theme_counts(g).items(), key=lambda kv: (-kv[1], kv[0]))[:2]
        f = lambda z: f"{z['acc']:.0f}% ({z['ok']}/{z['n']})" if z["n"] else "no orders"
        rows.append((q["acc"], [a, q["n"], f"{q['acc']:.1f}%", q["ocr"], q["po"], f(o5), f(n5),
                                ", ".join(f"{k} ({v})" for k, v in top) or "none"]))
    L += ["## Accounts, last 20 logged days", "",
          "Accounts with 15 or more orders, lowest accuracy first (top 15).", ""]
    L += table(["Account", "Orders", "Accuracy", "OCR", "PO", "Previous 5 days", "Last 5 days", "Main OCR categories"],
               [r for _, r in sorted(rows, key=lambda r: r[0])[:15]])
    ac = mon[mon.acc]
    ff = ac[ac["AX Comments"].str.contains(FALSE_FLAG, case=False, regex=True)]
    err = ac[ac["AX Comments"].str.contains(r"not captured|incorrect|wrong", case=False)
             & ~ac["AX Comments"].str.contains(FALSE_FLAG, case=False, regex=True)]
    L += ["## Hidden inside \"Accurate Orders\", last 20 logged days", "",
          f"- {len(ff)} orders were marked accurate but the reviewer noted an unnecessary flag.",
          f"- {len(err)} orders were marked accurate although the comment describes a capture error.", ""]
    L += [f"## All OCR errors on {last:%d %b}", ""]
    L += table(["Batch", "Account", "PO", "Reviewer comment"],
               [[r["Allotment"], cell(r["Distributor"], 45),
                 # Sheets sometimes turns a missing/typed PO number into a date
                 cell(r["PO Number"]) if not isinstance(r["PO Number"], datetime.datetime) else "(date in sheet)",
                 cell(r["AX Comments"])] for _, r in t[t.ocr].iterrows()])
    return "\n".join(L)


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    notes = open(sys.argv[3], encoding="utf-8").read() if len(sys.argv) == 4 else ""
    with open(sys.argv[2], "w", encoding="utf-8") as f:
        f.write(render(load(sys.argv[1]), notes))
    print("Wrote", sys.argv[2])
