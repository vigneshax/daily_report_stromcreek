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

Optional third argument sets the run date (defaults to today). Required columns:
`Date, Processed By, Message ID, Order Status, PO Number, Distributor, AX Comments, Issue related`
(extra columns such as `Secondary Cat for OCR Issue`, `Dev Notes`, `Status` are tolerated).

Metrics: **OCR accuracy** counts only `OCR Issue` / `OCR / Email Format` as misses;
**strict accuracy** also counts `PO Issue` and `Storm Creek Issue`. Pre-filled
placeholder rows (date only, no distributor/message ID) and rows with a blank
`Issue related` are excluded. The report focuses on the latest day with reviewed
orders and compares it with the previous day, last 5 vs prior 5 days, weekly
trend, and last 10 vs prior 20 days for error themes and accounts.

## Known limitation

The Google Drive export used to pull the CSV only returns the sheet's default
tab ("Live Orders") at full row fidelity. The spreadsheet's other tabs
("Errors Encountered", "External Errors - Client", "Action Tracker",
"Distributor Wise issues") are read at sample fidelity only and are folded
into the report as qualitative context, not full row-level stats.
