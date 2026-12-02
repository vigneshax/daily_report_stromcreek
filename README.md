# Daily OCR Accuracy Report — Storm Creek

Generates a daily report from the "Live Orders" tab of the tracker sheet:
https://docs.google.com/spreadsheets/d/1SGFQmGZ59tKD4tdWKG3o1acZsZtZM85kN3sbUKUSGH4

Each run:
1. Pulls the "Live Orders" sheet (CSV export via the Google Drive connector).
2. Runs `scripts/generate_report.py` on that CSV. The report focuses on the
   latest reviewed day (at least 50% of rows labelled in "Issue related") and
   compares it with the previous 5 and 20 working days:
   - headline accuracy and error-type split (OCR / PO / Email Format / Storm Creek)
   - error categories, classified from the "AX Comments" text and rated per 100 orders
   - account trends: the day's flagged accounts, the biggest movers (5d vs 20d)
     and the persistently weakest accounts
   - daily (15-day) and weekly accuracy trend
   - reviewer flag rates and the day's full error log
3. Writes the result to `reports/YYYY-MM-DD.md` and adds a hand-written
   "Key takeaways" section at the top.

Accuracy = Accurate Orders ÷ reviewed orders. Rows whose "Issue related" is
blank, and rows commented "Duplicate", are excluded.

## Regenerating a report manually

```
python3 scripts/generate_report.py path/to/live_orders.csv reports/YYYY-MM-DD.md [YYYY-MM-DD]
```

Required columns: `Date, Processed By, PO Number, Distributor, AX Comments, Issue related`
(other columns are ignored, so new sheet columns don't break the script).

## Known limitation

The Google Drive export used to pull the CSV only returns the sheet's default
tab ("Live Orders") at full row fidelity. The spreadsheet's other tabs
("Errors Encountered", "External Errors - Client", "Action Tracker",
"Distributor Wise issues") are read at sample fidelity only and are folded
into the report as qualitative context, not full row-level stats.
