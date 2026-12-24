# Daily OCR Accuracy Report — Storm Creek

Generates a daily report from the tracker sheet:
https://docs.google.com/spreadsheets/d/1SGFQmGZ59tKD4tdWKG3o1acZsZtZM85kN3sbUKUSGH4

Each run:
1. Export the whole spreadsheet as `.xlsx` via the Google Drive connector
   (`exportMimeType` = `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`).
   This includes every tab in full; the CSV export only returns the first tab.
2. Run the generator to get the numbers, then write the day's findings in a notes
   file and run it again with the notes included.
3. Save to `reports/YYYY-MM-DD.md`, named by run date. The report covers the latest
   date in "Live Orders", normally the day before.

```
python3 -I scripts/generate_report.py tracker.xlsx reports/YYYY-MM-DD.md [notes.md]
```

Requires `openpyxl`.

## Definitions

- Accuracy = "Accurate Orders" / all logged orders. Rejected files have no verdict
  and count against accuracy.
- OCR errors = "OCR Issue" + "OCR / Email Format".
- Error categories are keyword matches on reviewer comments (`THEMES` in the script),
  because the sheet's secondary category column is not always filled in.
