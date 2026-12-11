# Daily OCR Accuracy Report — Storm Creek

Generates a daily report from the "Live Orders" tab of the tracker sheet:
https://docs.google.com/spreadsheets/d/1SGFQmGZ59tKD4tdWKG3o1acZsZtZM85kN3sbUKUSGH4

Each run:
1. Pulls the "Live Orders" sheet (CSV export via the Google Drive connector).
2. Runs `scripts/generate_report.py` on that CSV. The report focuses on the
   latest reviewed day and covers: headline accuracy + OCR-only accuracy vs
   prev day / 5-day / 20-day / month-to-date; that day's errors by field
   category with the full list of OCR errors to fix; weekly category trend;
   account (distributor) trends — repeat offenders and accounts getting
   better/worse; daily and monthly accuracy trend; and "where improvement is
   needed" recommendations.
3. Writes the result to `reports/YYYY-MM-DD.md` (date = the day reported on).

Placeholder rows (date only) and file-rejected orders are excluded from accuracy.

## Regenerating a report manually

```
python3 scripts/generate_report.py path/to/live_orders.csv reports/YYYY-MM-DD.md [YYYY-MM-DD]
```

Columns used: `Date, Processed By, Message ID, Order Status, PO Number,
Distributor, AX Comments, Issue related, Secondary Cat for OCR Issue` (extra
columns are ignored).

## Known limitation

The Google Drive export used to pull the CSV only returns the sheet's default
tab ("Live Orders") at full row fidelity. The spreadsheet's other tabs
("Errors Encountered", "External Errors - Client", "Action Tracker",
"Distributor Wise issues") are read at sample fidelity only and are folded
into the report as qualitative context, not full row-level stats.
