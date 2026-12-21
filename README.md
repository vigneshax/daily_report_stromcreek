# Daily OCR Accuracy Report — Storm Creek

Generates a daily report from the "Live Orders" tab of the tracker sheet:
https://docs.google.com/spreadsheets/d/1SGFQmGZ59tKD4tdWKG3o1acZsZtZM85kN3sbUKUSGH4

Each run:
1. Pulls the "Live Orders" sheet (CSV export via the Google Drive connector).
2. Runs `scripts/generate_report.py` on that CSV to categorize errors ("Issue
   related" + recurring themes in "AX Comments"), compute per-day/per-distributor/
   per-associate accuracy, and flag where accuracy is weakest.
3. Writes the result to `reports/YYYY-MM-DD.md`.

## Regenerating a report manually

```
python3 scripts/generate_report.py path/to/live_orders.csv reports/YYYY-MM-DD.md [YYYY-MM-DD]
```

Columns are matched by header name, so extra columns (Secondary Cat, Dev Notes,
Status...) are fine. Required: Date, Processed By, PO Number, Distributor,
AX Comments, Issue related.

## Report contents (focused on the latest logged day)
1. Headline: order accuracy and **OCR accuracy** (OCR Issue + OCR/Email Format
   only; PO Issue and Storm Creek Issue are not OCR defects) for latest day,
   previous day, last 5 days, prior 20 days, all-time.
2. Weekly trend (8 weeks) and daily trend (10 working days).
3. Error themes from AX Comments (rate per 100 orders, 5d vs prior 20d) and the
   full list of flagged orders on the latest day.
4. Accounts: highest OCR error volume, getting worse / improving (10d vs prior
   10d), chronic accounts (OCR errors on 3+ of the last 20 days).
5. Reviewer flag rates (last 5 days).
6. Auto-ranked improvement areas with top accounts and example comments.

## Known limitation

The Google Drive export used to pull the CSV only returns the sheet's default
tab ("Live Orders") at full row fidelity. The spreadsheet's other tabs
("Errors Encountered", "External Errors - Client", "Action Tracker",
"Distributor Wise issues") are read at sample fidelity only and are folded
into the report as qualitative context, not full row-level stats.
