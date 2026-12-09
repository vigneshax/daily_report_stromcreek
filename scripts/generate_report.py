#!/usr/bin/env python3
"""
Storm Creek daily OCR accuracy/error report.

Source: "Live Orders" tab of the tracker spreadsheet
https://docs.google.com/spreadsheets/d/1SGFQmGZ59tKD4tdWKG3o1acZsZtZM85kN3sbUKUSGH4
(exported as CSV via the Google Drive connector).

Usage:
    python3 generate_report.py <live_orders.csv> <output_report.md> [YYYY-MM-DD]

The optional date is the run date (defaults to today). The report focuses on
the most recent logged day on or before the run date, and puts it in context
of the last 7 / 28 logged days and the weekly trend.

Required columns: Date, Processed By, Distributor, AX Comments, Issue related.
Optional columns used when present: Secondary Cat for OCR Issue,
Distributor wise, Dev Notes, Status, Order Status.

Accuracy definition: Accurate Orders / orders that carry a reviewer label in
"Issue related". Rows with a blank label (duplicates, rejections, system
failures) are reported separately and excluded from the denominator.
"""
import csv
import datetime
import re
import sys
from collections import Counter, defaultdict

ACCURATE = "Accurate Orders"
LABELS = ["OCR Issue", "OCR / Email Format", "PO Issue", "Storm Creek Issue"]
OCR_LABELS = {"OCR Issue", "OCR / Email Format"}  # errors that are ours to fix

# Field-level error categories, matched against each sub-error of a comment.
# Order matters: first match wins for a fragment.
FIELD_CATEGORIES = [
    ("Reviewer false flag (field was correct)", r"unnecessar(il)?y flagged|flagged .{0,20}which was correct"),
    ("Line records / products not created", r"line records?|lines? (was|were) not|did not (enter|capture) (the )?lines?|entered (\d+ )?new lines?|products? (details )?were not captured|failed to create|all \d+ lines"),
    ("Preferred ship date", r"ship ?date"),
    ("STC (ship-to-credit)", r"\bSTC\b|state to credit"),
    ("Reporting Group (RG/AIM/Facilis)", r"reporting group|\bRG\b|\bAIM\b|facilis"),
    ("PO total / FF (freight)", r"po total|\bFF\b|unit (price|cost)"),
    ("Account number / Shipping acct ID", r"acc?o+unt|acct|shipp(er|ing) (number|id|account)|ups shipper"),
    ("Ship method / carrier", r"ship(ping)? method|carrier|ground|overnight|next day|2nd day|3 day|usps"),
    ("PO number", r"po ?(number|#|no\b)|po# "),
    ("PO contact / email", r"contact|e-?mail"),
    ("Order type (sample/blank/PSST)", r"order type|psst"),
    ("Company name / Ship-to duplicated", r"company name|both ship ?to"),
    ("Ship-to / Address lines", r"ship ?to|address|attn|second line|line 2|unnecessary .{0,80} was captured"),
    ("Product color", r"colou?r|jet ?(gray|/)|jt/|carbon green"),
    ("Part ID / Product code", r"part ?id|product|item|\bsku\b|incorrect line|system captures? \w*\d"),
    ("Product size", r"\bsize\b|\b(xs|xl|2xl|3xl|4xl)\b"),
    ("Quantity", r"\bqty\b|quantity|quatity"),
]

# Fragments that describe a PO/catalog problem rather than an extraction miss.
NOT_OCR_PATTERN = re.compile(
    r"not available in ppc|is not available|not (provided|mentioned|specified|given)|"
    r"has not (specified|mentioned)|does not mention|didn'?t mention|not sure|"
    r"not listed|not set ?up|invalid|split ship", re.IGNORECASE)

PO_ISSUE_TYPES = [
    ("Ship-to missing on PO (used distributor addr)", r"(ship(ping)? ?(to )?address|ship to|any address).{0,40}(not|n't)|not .{0,30}(ship(ping)? ?(to )?address)|distributor'?s? address"),
    ("Color/size unavailable in PPC", r"not availabl?e|ppc"),
    ("Color/size/qty not specified on PO", r"(colou?r|size|qty|quantity).{0,40}not (mention|specif|provid)|not (mention|specif|provid).{0,40}(colou?r|size|qty|quantity)|not sure about (correct )?(colou?r|size|blue|gray|grey)|multiple shades"),
    ("Invalid / incorrect product ID on PO", r"(incorrect|invalid|not a valid).{0,30}(product|item|part)|product (id|code).{0,30}(incorrect|invalid)"),
    ("Freight / ship account / method unclear", r"\bFF\b|shipping account|ship method|fedex|ups|freight|pricing|total cost"),
    ("Split shipping requested", r"split ship"),
]

SPLIT_PATTERN = re.compile(r"(?:^|\s|,)\s*(?:\d[\).]|\(\d\))\s*")


def parse_date(s):
    try:
        m, d, y = s.strip().split("/")
        return datetime.date(int(y), int(m), int(d))
    except (ValueError, AttributeError):
        return None


def norm_dist(s):
    return re.sub(r"[\s,]+$", "", (s or "").strip())


def load_rows(csv_path):
    with open(csv_path, newline="", encoding="utf-8") as f:
        raw = list(csv.DictReader(f))
    rows = []
    for r in raw:
        d = parse_date(r.get("Date", ""))
        if not d:
            continue
        r["_date"] = d
        r["_label"] = (r.get("Issue related") or "").strip()
        r["_dist"] = norm_dist(r.get("Distributor"))
        r["_comment"] = re.sub(r"\s+", " ", (r.get("AX Comments") or "")).strip()
        rows.append(r)
    return rows


def split_fragments(comment):
    parts = [p.strip(" ,.;") for p in SPLIT_PATTERN.split(comment)]
    return [p for p in parts if p]


def classify_fragment(frag):
    for name, pat in FIELD_CATEGORIES:
        if re.search(pat, frag, re.IGNORECASE):
            return name
    return "Other / uncategorized"


def ocr_field_errors(rows):
    """Counter of field categories over sub-errors of OCR-labeled rows.
    Fragments that read as PO/catalog problems are excluded."""
    c = Counter()
    for r in rows:
        if r["_label"] not in OCR_LABELS:
            continue
        frag = re.sub(r"^all ok\s*-?\s*", "", r["_comment"], flags=re.IGNORECASE)
        for f in split_fragments(frag):
            if NOT_OCR_PATTERN.search(f) and not re.search(r"captur", f, re.IGNORECASE):
                continue
            c[classify_fragment(f)] += 1
    return c


def po_issue_types(rows):
    c = Counter()
    for r in rows:
        if r["_label"] != "PO Issue":
            continue
        hit = False
        for name, pat in PO_ISSUE_TYPES:
            if re.search(pat, r["_comment"], re.IGNORECASE):
                c[name] += 1
                hit = True
        if not hit:
            c["Other"] += 1
    return c


def stats(recs):
    labeled = [r for r in recs if r["_label"]]
    n = len(labeled)
    acc = sum(1 for r in labeled if r["_label"] == ACCURATE)
    by = Counter(r["_label"] for r in labeled)
    return dict(n=n, acc=acc, pct=(acc / n * 100 if n else 0.0),
                ocr=by["OCR Issue"] + by["OCR / Email Format"],
                ocr_only=by["OCR Issue"], email=by["OCR / Email Format"],
                po=by["PO Issue"], sc=by["Storm Creek Issue"],
                unlabeled=len(recs) - n)


def pct(a, b):
    return a / b * 100 if b else 0.0


def ocr_rate(s):
    return pct(s["ocr"], s["n"])


def fmt_delta(x, unit="pts"):
    return f"{'+' if x >= 0 else ''}{x:.1f} {unit}"


def render_report(rows, run_date):
    by_date = defaultdict(list)
    for r in rows:
        by_date[r["_date"]].append(r)
    days = sorted(d for d in by_date if d <= run_date)
    if not days:
        raise SystemExit("No logged days on or before run date")
    latest = days[-1]
    last7 = days[-7:]
    prev7 = days[-14:-7]
    last28 = days[-28:]
    base28 = days[-35:-7]  # baseline excluding the latest week

    R = lambda ds: [r for d in ds for r in by_date[d]]
    s_latest, s7, sp7, s28 = stats(by_date[latest]), stats(R(last7)), stats(R(prev7)), stats(R(last28))
    s_all = stats(R(days))

    L = []
    w = L.append
    w(f"# Storm Creek OCR Daily Report — {run_date}")
    w("")
    w(f"Source: Live Orders sheet · {sum(1 for d in days for _ in by_date[d])} rows "
      f"from {days[0]} to {latest} · report day = **{latest}** (latest logged day).")
    w("")
    w("Accuracy = Accurate Orders ÷ orders with a reviewer label. "
      "\"OCR error rate\" = (OCR Issue + OCR / Email Format) ÷ labeled orders — "
      "this is the part that is ours to fix; PO Issue and Storm Creek Issue are client/master-data side.")
    w("")

    # ---- Headline
    w("## Headline")
    w("")
    w("| Window | Orders | Accuracy | OCR error rate | OCR errs | PO Issue | Storm Creek |")
    w("|---|---|---|---|---|---|---|")
    for name, s in [(f"Latest day ({latest})", s_latest), ("Last 7 logged days", s7),
                    ("Previous 7 logged days", sp7), ("Last 28 logged days", s28),
                    (f"All time (since {days[0]})", s_all)]:
        w(f"| {name} | {s['n']} | {s['pct']:.1f}% | {ocr_rate(s):.1f}% | {s['ocr']} | {s['po']} | {s['sc']} |")
    w("")
    d_acc = s_latest["pct"] - s7["pct"]
    d_ocr = ocr_rate(s_latest) - ocr_rate(s7)
    wk_acc = s7["pct"] - sp7["pct"]
    wk_ocr = ocr_rate(s7) - ocr_rate(sp7)
    w(f"- Latest day vs 7-day average: accuracy {fmt_delta(d_acc)}, OCR error rate {fmt_delta(d_ocr)}.")
    w(f"- This week vs last week: accuracy {fmt_delta(wk_acc)}, OCR error rate {fmt_delta(wk_ocr)}.")
    w("")

    # ---- Weekly trend
    w("## Weekly trend")
    w("")
    w("| Week starting | Days | Orders | Accuracy | OCR error rate | PO Issue rate | Email-format errs |")
    w("|---|---|---|---|---|---|---|")
    weeks = defaultdict(list)
    for d in days:
        weeks[d - datetime.timedelta(days=d.weekday())].append(d)
    for wk in sorted(weeks):
        s = stats(R(weeks[wk]))
        w(f"| {wk} | {len(weeks[wk])} | {s['n']} | {s['pct']:.1f}% | {ocr_rate(s):.1f}% | "
          f"{pct(s['po'], s['n']):.1f}% | {s['email']} |")
    w("")

    # ---- Daily, last 10
    w("## Daily trend (last 10 logged days)")
    w("")
    w("| Date | Orders | Accuracy | OCR Issue | OCR/Email Fmt | PO Issue | Storm Creek | Unlabeled |")
    w("|---|---|---|---|---|---|---|---|")
    for d in days[-10:]:
        s = stats(by_date[d])
        w(f"| {d} | {s['n']} | {s['pct']:.1f}% | {s['ocr_only']} | {s['email']} | {s['po']} | {s['sc']} | {s['unlabeled']} |")
    w("")

    # ---- Error categorization
    f7 = ocr_field_errors(R(last7))
    fb = ocr_field_errors(R(base28))
    fl = ocr_field_errors(by_date[latest])
    n7, nb = s7["n"], stats(R(base28))["n"]
    w("## OCR error categorization (which field is going wrong)")
    w("")
    w("Each reviewer comment is split into its individual errors (\"1) … 2) …\") and each is mapped to a field. "
      "Fragments that describe a PO/catalog problem (e.g. \"not available in PPC\") are excluded. "
      "Rate = errors per 100 labeled orders, so it is comparable across windows of different volume.")
    w("")
    w(f"| Field | Latest day | Last 7 days | Rate /100 (7d) | Rate /100 (prior 4 wks) | Trend |")
    w("|---|---|---|---|---|---|")
    cats = sorted(set(f7) | set(fb), key=lambda k: -(f7[k] * 1000 + fb[k]))
    rising = []
    for k in cats:
        r7, rb = pct(f7[k], n7), pct(fb[k], nb)
        if k.startswith(("Other", "Reviewer")):
            trend = "—"
        elif f7[k] >= 3 and r7 > rb * 1.5 and r7 - rb >= 0.15:
            trend = "⬆ rising"
            rising.append((k, r7, rb))
        elif fb[k] >= 3 and r7 < rb * 0.5:
            trend = "⬇ improving"
        else:
            trend = "→ flat"
        w(f"| {k} | {fl[k]} | {f7[k]} | {r7:.2f} | {rb:.2f} | {trend} |")
    w("")

    p7 = po_issue_types(R(last7))
    w("### PO Issue breakdown, last 7 days (client-side, not OCR)")
    w("")
    w("| Type | Count |")
    w("|---|---|")
    for k, v in p7.most_common():
        w(f"| {k} | {v} |")
    w("")

    # ---- Latest-day action list
    w(f"## Action list — every OCR error on {latest}")
    w("")
    w("| # | Distributor | Label | Fields | Reviewer comment |")
    w("|---|---|---|---|---|")
    i = 0
    for r in by_date[latest]:
        if r["_label"] in OCR_LABELS:
            i += 1
            fields = sorted(ocr_field_errors([r]))
            com = r["_comment"].replace("|", "/")
            w(f"| {i} | {r['_dist'] or '—'} | {r['_label']} | {', '.join(fields) or '—'} | {com} |")
    if i == 0:
        w("| – | – | – | – | No OCR errors logged |")
    w("")
    sysfail = [r for r in by_date[latest] if not r["_label"]
               and r["_comment"] and not re.fullmatch(r"duplicate", r["_comment"], re.IGNORECASE)]
    if sysfail:
        w(f"Unlabeled rows on {latest} that aren't duplicates (check for system failures):")
        w("")
        for r in sysfail:
            w(f"- {r['_dist'] or '(no distributor)'}: {r['_comment']}")
        w("")

    # ---- Accounts
    w("## Accounts (distributors)")
    w("")
    d14 = days[-14:]
    dbase = days[-44:-14]
    cur, base = defaultdict(list), defaultdict(list)
    for r in R(d14):
        if r["_dist"]:
            cur[r["_dist"]].append(r)
    for r in R(dbase):
        if r["_dist"]:
            base[r["_dist"]].append(r)
    recs_by_dist14 = cur
    acct = []
    for dist, recs in cur.items():
        s = stats(recs)
        if s["n"] < 8:
            continue
        sb = stats(base.get(dist, []))
        acct.append((dist, s, sb))
    acct.sort(key=lambda x: (-ocr_rate(x[1]), -x[1]["n"]))
    w(f"### Highest OCR error rate, last 14 logged days ({d14[0]} → {latest}, min 8 orders)")
    w("")
    w("| Distributor | Orders | Accuracy | OCR errs | OCR error rate | Prior 30 days OCR rate | Change |")
    w("|---|---|---|---|---|---|---|")
    for dist, s, sb in acct[:12]:
        if s["ocr"] == 0:
            break
        prior = f"{ocr_rate(sb):.1f}% (n={sb['n']})" if sb["n"] else "new"
        chg = fmt_delta(ocr_rate(s) - ocr_rate(sb)) if sb["n"] else "—"
        w(f"| {dist} | {s['n']} | {s['pct']:.1f}% | {s['ocr']} | {ocr_rate(s):.1f}% | {prior} | {chg} |")
    w("")

    # recurring offenders: OCR errors on >=3 distinct days in last 28 days
    rec_days = defaultdict(set)
    rec_fields = defaultdict(Counter)
    for r in R(last28):
        if r["_label"] in OCR_LABELS and r["_dist"]:
            rec_days[r["_dist"]].add(r["_date"])
            rec_fields[r["_dist"]].update(ocr_field_errors([r]))
    recurring = sorted(((k, v) for k, v in rec_days.items() if len(v) >= 3), key=lambda kv: -len(kv[1]))
    w(f"### Recurring offenders (OCR errors on 3+ separate days in last 28 logged days)")
    w("")
    if recurring:
        w("| Distributor | Days with OCR errors | Most recent | Top fields |")
        w("|---|---|---|---|")
        for k, v in recurring[:12]:
            top = ", ".join(f"{f} ({n})" for f, n in rec_fields[k].most_common(3))
            w(f"| {k} | {len(v)} | {max(v)} | {top} |")
    else:
        w("None.")
    w("")

    # improved accounts
    improved = []
    for dist, recs in base.items():
        sb = stats(recs)
        sc_ = stats(cur.get(dist, []))
        if sb["n"] >= 15 and sc_["n"] >= 8 and ocr_rate(sb) >= 10 and ocr_rate(sc_) <= ocr_rate(sb) / 2:
            improved.append((dist, sb, sc_))
    if improved:
        w("### Accounts that improved (OCR rate halved vs prior 30 days)")
        w("")
        for dist, sb, sc_ in sorted(improved, key=lambda x: -ocr_rate(x[1])):
            w(f"- {dist}: {ocr_rate(sb):.1f}% → {ocr_rate(sc_):.1f}% ({sc_['n']} orders in last 14 days)")
        w("")

    # ---- Reviewers
    w("## Reviewer flag rates, last 7 days")
    w("")
    w("Large gaps between reviewers on similar volume can mean inconsistent labeling rather than OCR quality.")
    w("")
    w("| Processed By | Orders | Accuracy | OCR error rate | PO Issue rate |")
    w("|---|---|---|---|---|")
    rv = defaultdict(list)
    for r in R(last7):
        if (r.get("Processed By") or "").strip():
            rv[r["Processed By"].strip()].append(r)
    for k, recs in sorted(rv.items(), key=lambda kv: -len(kv[1])):
        s = stats(recs)
        w(f"| {k} | {s['n']} | {s['pct']:.1f}% | {ocr_rate(s):.1f}% | {pct(s['po'], s['n']):.1f}% |")
    w("")

    # ---- Dev tracker
    st = Counter((r.get("Status") or "").strip() for r in rows if (r.get("Status") or "").strip())
    if st:
        w("## Dev tracker (Status column on Live Orders)")
        w("")
        w(", ".join(f"{k}: {v}" for k, v in st.most_common()))
        w("")
        latest_status = max((r["_date"] for r in rows if (r.get("Status") or "").strip()), default=None)
        open_ocr_since = [r for r in rows if r["_label"] in OCR_LABELS and latest_status
                          and r["_date"] > latest_status]
        if latest_status:
            w(f"Last Status update was on rows dated {latest_status}; "
              f"{len(open_ocr_since)} OCR-labeled rows logged after that date have no Dev Notes/Status yet.")
            w("")

    # ---- Where improvement is needed (rule-based)
    w("## Where improvement is needed")
    w("")
    recs_out = []
    top_fields = [k for k, _ in f7.most_common() if k != "Other / uncategorized"][:3]
    if top_fields:
        recs_out.append("**Top OCR fields this week:** " + "; ".join(
            f"{k} ({f7[k]} errors, {pct(f7[k], n7):.2f}/100 orders)" for k in top_fields) + ".")
    drivers = defaultdict(Counter)
    for r in R(last7):
        for f in ocr_field_errors([r]):
            drivers[f][r["_dist"] or "(no distributor)"] += 1
    for k, r7, rb in rising:
        who = ", ".join(f"{d} ({n})" for d, n in drivers[k].most_common(3))
        recs_out.append(f"**Rising: {k}** — {r7:.2f}/100 orders this week vs {rb:.2f}/100 over the prior 4 weeks. "
                        f"Driven by: {who}.")
    for dist, s, sb in acct[:3]:
        if s["ocr"] >= 3:
            fields = rec_fields[dist].most_common(2)
            done = [r["_date"] for r in rows if r["_dist"] == dist and (r.get("Status") or "").strip().lower() == "done"]
            after = sum(1 for r in recs_by_dist14[dist] if r["_label"] in OCR_LABELS and done and r["_date"] > max(done))
            note = (f" Dev Status marked Done on {max(done)} rows, but {after} OCR error(s) logged since (check whether they are the same field or a new one)."
                    if done and after else "")
            recs_out.append(f"**{dist}** — {ocr_rate(s):.0f}% OCR error rate over the last 14 days ({s['ocr']}/{s['n']}); "
                            f"main fields: {', '.join(f for f, _ in fields) or 'n/a'}. Candidate for a distributor-specific rule.{note}")
    if s_latest["email"]:
        recs_out.append(f"{s_latest['email']} \"OCR / Email Format\" errors on {latest} — orders where the PO lives in the email body; check the email-body parsing path.")
    if wk_ocr > 1:
        recs_out.append(f"OCR error rate rose {wk_ocr:.1f} pts week-over-week ({ocr_rate(sp7):.1f}% → {ocr_rate(s7):.1f}%).")
    elif wk_ocr < -1:
        recs_out.append(f"OCR error rate fell {-wk_ocr:.1f} pts week-over-week ({ocr_rate(sp7):.1f}% → {ocr_rate(s7):.1f}%) — recent fixes are holding.")
    for i, t in enumerate(recs_out, 1):
        w(f"{i}. {t}")
    w("")
    return "\n".join(L), dict(latest=latest, s_latest=s_latest, s7=s7, sp7=sp7, f7=f7,
                              rising=rising, acct=acct[:3])


def main():
    if len(sys.argv) not in (3, 4):
        print(__doc__)
        sys.exit(1)
    csv_path, out_path = sys.argv[1], sys.argv[2]
    run_date = datetime.date.fromisoformat(sys.argv[3]) if len(sys.argv) == 4 else datetime.date.today()
    rows = load_rows(csv_path)
    report, _ = render_report(rows, run_date)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(report)
    print(f"Wrote report to {out_path}")


if __name__ == "__main__":
    main()
