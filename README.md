# Daily OCR Accuracy Report — Storm Creek

Generates a daily report from the "Live Orders" tab of the tracker sheet:
https://docs.google.com/spreadsheets/d/1SGFQmGZ59tKD4tdWKG3o1acZsZtZM85kN3sbUKUSGH4

Each run:
1. Pulls the "Live Orders" sheet (CSV export via the Google Drive connector).
2. Runs `scripts/generate_report.py` on that CSV. It compares the latest logged
   day with the last 5 and prior 20 logged days, groups OCR errors by theme and
   account, and lists every non-accurate order from the latest day.
3. Replaces the `<!-- ANALYSIS -->` marker in the output with a written summary
   and a prioritized fix list.
4. Runs `scripts/report_to_html.py` and publishes the page as a private Claude
   artifact titled "Storm Creek OCR report" (republish the same one each day).

Reports hold client names, POs and account numbers. While this repository is
public, do not commit new files under `reports/`; `.gitignore` excludes them.

## Regenerating a report manually

```
python3 scripts/generate_report.py path/to/live_orders.csv reports/YYYY-MM-DD.md
```

Columns are read by name. Required: `Date`, `Processed By`, `Order Status`,
`PO Number`, `Distributor`, `AX Comments`, `Issue related`, `Sr No`.

## Other tabs

The CSV export only returns the default tab ("Live Orders"). To read the other
tabs, export the sheet as .xlsx (`Live - API CD` holds each account's reporting
group and account number; `External Errors - Client` holds client-reported errors).
