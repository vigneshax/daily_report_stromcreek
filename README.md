# Daily OCR Accuracy Report — Storm Creek

Generates a daily report from the "Live Orders" tab of the tracker sheet:
https://docs.google.com/spreadsheets/d/1SGFQmGZ59tKD4tdWKG3o1acZsZtZM85kN3sbUKUSGH4

Each run:
1. Pulls the "Live Orders" sheet (CSV export via the Google Drive connector).
2. Runs `scripts/generate_report.py` on that CSV. The report covers the latest
   fully-reviewed day, since the current day is usually still being reviewed:
   - overall accuracy, plus OCR-only accuracy that leaves out PO and Storm Creek issues
   - comparison with the prior 5 days, week over week, the last 30 days, and by month
   - OCR error fields grouped from "AX Comments", with rising/falling trends
   - a fix list of every error flagged on the report day
   - repeat-failure accounts and the accounts with the lowest accuracy
   - false flags (correct fields the app still flagged for review)
3. Writes the result to `reports/<run date>.md`.

## Regenerating a report manually

```
python3 scripts/generate_report.py path/to/live_orders.csv reports/YYYY-MM-DD.md [report-day YYYY-MM-DD]
```

Columns are read by name. The required ones are `Date, Processed By, PO Number,
Distributor, AX Comments, Issue related`.

## Known limitation

The Google Drive export used to pull the CSV only returns the sheet's default
tab ("Live Orders") at full row fidelity. The spreadsheet's other tabs
("Errors Encountered", "External Errors - Client", "Action Tracker",
"Distributor Wise issues") are read at sample fidelity only and are folded
into the report as qualitative context, not full row-level stats.
