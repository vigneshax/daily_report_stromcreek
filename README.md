# Daily OCR Accuracy Report — Storm Creek

Generates a daily report from the tracker sheet:
https://docs.google.com/spreadsheets/d/1SGFQmGZ59tKD4tdWKG3o1acZsZtZM85kN3sbUKUSGH4

Each run:
1. Export the sheet as `.xlsx` through the Google Drive connector (this returns every tab in full; CSV returns only the first).
2. Run the script, then investigate anything unusual on the latest logged day.
3. Write the analysis to a notes file and re-run with it to produce `reports/YYYY-MM-DD.md`.

```
python3 scripts/generate_report.py tracker.xlsx reports/YYYY-MM-DD.md [insights.md]
```

Needs `pandas` and `openpyxl`. The exported tracker contains customer data, so do not commit it.

Accuracy is Accurate Orders divided by categorised orders. Reports before
2026-12-25 divided by all logged rows, so their figures are slightly lower.
