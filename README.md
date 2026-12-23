# Daily OCR Accuracy Report: Storm Creek

Daily report from the tracker workbook:
https://docs.google.com/spreadsheets/d/1SGFQmGZ59tKD4tdWKG3o1acZsZtZM85kN3sbUKUSGH4

Each run:
1. Download the whole workbook as `.xlsx` through the Google Drive connector (this includes every tab).
2. Run the script. It reads "Live Orders" and "Fully Automated Order", reports on the latest logged date,
   and compares the last 10 working days with the 10 before.
3. Read the flagged comments, write a short analysis, and pass it with `--notes`.
4. Save as `reports/YYYY-MM-DD.md` (run date).

```
pip install openpyxl
python3 -I scripts/generate_report.py tracker.xlsx reports/YYYY-MM-DD.md --notes notes.md
```

## Reading the numbers

- **Order accuracy**: orders tagged "Accurate Orders" / all orders logged that day.
- **OCR error rate**: orders tagged "OCR Issue" or "OCR / Email Format" / all orders logged.
- Error themes come from pattern-matching reviewer comments on OCR-tagged orders. One order can count in several,
  and OCR misses described on orders with another tag are not in the tables.
