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
python3 scripts/generate_report.py path/to/live_orders.csv reports/YYYY-MM-DD.md
```

Optional `--day M/D/YYYY` picks the report day; by default it is the latest
logged date in the sheet. Required columns: `Date, Processed By, Order Status,
Distributor, AX Comments, Issue related` (extra columns are ignored).

## What the report contains
1. Headline: OCR accuracy and overall accuracy for the report day vs previous
   day, last 7 logged days and prior 30 logged days.
2. OCR error categories (field-level, from AX Comments) with 7d-vs-30d trend.
3. Report-day OCR error action list (account, PO #, category, comment).
4. Account trends: repeat offenders (2+ error days in 14), worst 7-day OCR
   accuracy with change vs prior 30 days, and improved accounts.
5–6. Daily (14 days) and weekly accuracy trend.
7. Reviewer flag rates (labeling consistency check).
8. Where improvement is needed.

OCR accuracy counts only `OCR Issue` / `OCR / Email Format` as errors; rejected
files and duplicates are excluded from all denominators.

## Known limitation

The Google Drive export used to pull the CSV only returns the sheet's default
tab ("Live Orders") at full row fidelity. The spreadsheet's other tabs
("Errors Encountered", "External Errors - Client", "Action Tracker",
"Distributor Wise issues") are read at sample fidelity only and are folded
into the report as qualitative context, not full row-level stats.
