# Daily OCR Accuracy Report — Storm Creek

Generates a daily report from the "Live Orders" tab of the tracker sheet:
https://docs.google.com/spreadsheets/d/1SGFQmGZ59tKD4tdWKG3o1acZsZtZM85kN3sbUKUSGH4

Each run:
1. Pulls the "Live Orders" sheet (CSV export via the Google Drive connector).
2. Runs `scripts/generate_report.py` on that CSV. The report focuses on the latest
   logged day and puts it in context with the last 5 / prior 5 / last 20 / prior 20
   logged days, weekly trend, error themes (from "AX Comments"), account trends
   (regressing / improving distributors), recurring PO issues and reviewer volume.
3. Appends analyst notes ("Where improvement is needed") and writes `reports/YYYY-MM-DD.md`.

## Metrics
- **OCR accuracy** = 1 − (OCR Issue + OCR / Email Format) / reviewed orders, which counts only errors the OCR logic owns.
- **Order accuracy** = Accurate Orders / reviewed orders, which counts every flagged order (PO and Storm Creek issues included).
- Rows with a blank "Issue related" are treated as not reviewed and excluded.

## Regenerating a report manually

```
python3 scripts/generate_report.py path/to/live_orders.csv reports/YYYY-MM-DD.md [YYYY-MM-DD]
```

The script reads columns by name: Date, Processed By, PO Number, Distributor,
AX Comments, Issue related. Extra columns are ignored.
