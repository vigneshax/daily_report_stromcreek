# Daily OCR Accuracy Report — Storm Creek

Generates a daily report from the "Live Orders" tab of the tracker sheet:
https://docs.google.com/spreadsheets/d/1SGFQmGZ59tKD4tdWKG3o1acZsZtZM85kN3sbUKUSGH4

Each run:
1. Pulls the "Live Orders" sheet (CSV export via the Google Drive connector).
2. Runs `scripts/generate_report.py` on that CSV. The report focuses on the
   **latest logged day** and covers:
   - order accuracy vs **OCR accuracy**, where OCR accuracy counts only OCR Issue and
     OCR / Email Format rows; PO and Storm Creek issues are left out of the OCR misses
   - every flagged order that day, sorted into an error category (fix list)
   - error-category trend (last 5 vs prior 5 logged days, normalised per 100 orders)
   - daily (15 days) and weekly accuracy trend
   - account trends: worst accounts, repeat offenders and biggest movers
     (last 10 vs prior 10 days)
   - auto-generated "where improvement is needed" list and data-hygiene checks
3. Writes the result to `reports/<run-date>.md`.

## Regenerating a report manually

```
python3 scripts/generate_report.py path/to/live_orders.csv reports/YYYY-MM-DD.md [report-day YYYY-MM-DD]
```

Columns used: `Date, Processed By, PO Number, Distributor, AX Comments, Issue related`
and, when present, `Secondary Cat for OCR Issue`. The script reads columns by name,
so new columns in the sheet won't break it.

## Known limitation

The Google Drive export used to pull the CSV only returns the sheet's default
tab ("Live Orders") at full row fidelity. The spreadsheet's other tabs
("Errors Encountered", "External Errors - Client", "Action Tracker",
"Distributor Wise issues") are read at sample fidelity only and are folded
into the report as qualitative context, not full row-level stats.
