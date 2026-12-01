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

Optional 3rd argument: run date (`YYYY-MM-DD`); the report focuses on the latest
logged day on or before it.

Required columns (extra columns are ignored): `Date, Processed By, PO Number,
Distributor, AX Comments, Issue related`. `Secondary Cat for OCR Issue` is used
for sub-categories when filled in; otherwise the AX comment is pattern-matched.

Accuracy excludes rows with blank "Issue related" (duplicates / not yet reviewed).
"OCR accuracy" counts only app-attributable errors (`OCR Issue`, `OCR / Email Format`);
`PO Issue` and `Storm Creek Issue` are tracked separately.

Each report has auto-generated sections (headline, report-day errors, daily and
weekly trends, category movement, accounts, recurring accounts) plus a short
hand-written "Analyst notes" section.

## Known limitation

The Google Drive export used to pull the CSV only returns the sheet's default
tab ("Live Orders") at full row fidelity. The spreadsheet's other tabs
("Errors Encountered", "External Errors - Client", "Action Tracker",
"Distributor Wise issues") are read at sample fidelity only and are folded
into the report as qualitative context, not full row-level stats.
