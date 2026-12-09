# Daily OCR Accuracy Report — Storm Creek

Generates a daily report from the "Live Orders" tab of the tracker sheet:
https://docs.google.com/spreadsheets/d/1SGFQmGZ59tKD4tdWKG3o1acZsZtZM85kN3sbUKUSGH4

Each run:
1. Pulls the "Live Orders" sheet (CSV export via the Google Drive connector).
2. Runs `scripts/generate_report.py` on that CSV. The report focuses on the
   latest logged day and compares it with the last 7 / 28 logged days and the
   weekly trend. It covers:
   - accuracy and OCR error rate (OCR Issue + OCR / Email Format), with PO Issue
     and Storm Creek Issue shown separately as client/master-data side;
   - field-level OCR error categories: each reviewer comment is split into its
     numbered sub-errors and each is mapped to a field (Part ID, Account number,
     PO total/FF, STC, RG, ship method, …), with rising/improving flags;
   - an action list of every OCR error on the latest day;
   - accounts with the highest OCR error rate (last 14 days vs prior 30),
     recurring offenders, and accounts that improved;
   - reviewer flag rates (to spot labeling inconsistency);
   - Dev Notes / Status tracker coverage;
   - rule-based "where improvement is needed" items.
3. Writes the result to `reports/YYYY-MM-DD.md` (run date).

## Regenerating a report manually

```
python3 scripts/generate_report.py path/to/live_orders.csv reports/YYYY-MM-DD.md [YYYY-MM-DD]
```

Required columns: `Date, Processed By, Distributor, AX Comments, Issue related`.
Used when present: `Secondary Cat for OCR Issue, Distributor wise, Dev Notes, Status`.

Accuracy = Accurate Orders ÷ orders with a reviewer label. Rows with a blank
"Issue related" (duplicates, rejections, system failures) are excluded from the
denominator; non-duplicate ones on the latest day are listed for follow-up.

## Known limitation

The Drive CSV export only returns the default tab ("Live Orders"). The other
tabs ("Errors Encountered", "External Errors - Client", "Action Tracker",
"Distributor Wise issues") are not included in the automated stats.
