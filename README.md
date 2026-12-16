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

Optional third arg: run date (YYYY-MM-DD). The report covers the latest date
with reviewed rows (non-empty "Issue related"); placeholder rows with no review
yet are excluded from accuracy and noted as in-progress.

Metrics:
- Overall accuracy = Accurate Orders / reviewed orders.
- System (OCR/logic) accuracy = 1 - (OCR Issue + OCR / Email Format) / reviewed.
  PO Issue and Storm Creek Issue are tracked separately (not extraction defects).

Sections: headline (day vs prev day / 7d / prior 7d / 30d / all time), daily and
weekly trend, error themes (OCR vs PO-side) with week-over-week trend, worst and
repeat-offender accounts, most improved/declined accounts, associate view,
auto-generated action list, and every flagged order for the report day.

## Known limitation

The Google Drive export used to pull the CSV only returns the sheet's default
tab ("Live Orders") at full row fidelity. The spreadsheet's other tabs
("Errors Encountered", "External Errors - Client", "Action Tracker",
"Distributor Wise issues") are read at sample fidelity only and are folded
into the report as qualitative context, not full row-level stats.
