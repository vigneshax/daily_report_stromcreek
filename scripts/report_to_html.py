#!/usr/bin/env python3
"""Turns a finished report .md into one self-contained HTML page.

Usage: python3 report_to_html.py <report.md> <out.html> "<headline>"
Handles only the Markdown that generate_report.py and its summary use.
"""
import html
import re
import sys

CSS = """
:root{color-scheme:light dark;--bg:light-dark(#fff,#0c0c0c);--ink:light-dark(#111,#f2f2f2);--line:light-dark(#ccc,#444);--field:light-dark(#b8f5d0,#123a26)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 Inter,system-ui,sans-serif;overflow-x:clip}
.band{padding:clamp(28px,4vw,56px) max(5vw,16px)}.in{max-width:1100px;margin:auto}
header{background:var(--field)}
h1,h2{font-family:"Space Grotesk",Inter,system-ui,sans-serif;line-height:1.1}h1{font-size:clamp(32px,5vw,48px);margin:0 0 24px;max-width:22ch}
h2{font-size:24px;margin:44px 0 12px}p,li{max-width:70ch}li{margin:8px 0}
.day{display:grid;grid-template-columns:4em minmax(0,1fr);gap:10px;align-items:center;font-size:14px;margin:4px 0}
.day i{display:inline-block;height:14px;background:var(--ink);vertical-align:middle;margin-right:8px}
.scroll{overflow-x:auto}table{border-collapse:collapse;font-size:14px;width:100%}
th,td{padding:8px 12px 8px 0;border-bottom:1px solid var(--line);text-align:left;vertical-align:top;font-variant-numeric:tabular-nums}
th{font-weight:600}td:last-child{min-width:9em}
"""


def inline(s):
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", html.escape(s))


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split(" | ")]


def convert(lines):
    out, i, stack = [], 0, []

    def close(depth=0):
        while len(stack) > depth:
            out.append(f"</li></{stack.pop()}>")

    while i < len(lines):
        ln = lines[i]
        item = re.match(r"( *)(-|\d+\.) (.*)", ln)
        if ln.startswith("|"):
            close()
            out.append('<div class="scroll"><table><thead><tr>'
                       + "".join(f"<th>{inline(c)}</th>" for c in cells(ln))
                       + "</tr></thead><tbody>")
            i += 2
            while i < len(lines) and lines[i].startswith("|"):
                out.append("<tr>" + "".join(f"<td>{inline(c)}</td>"
                                            for c in cells(lines[i])) + "</tr>")
                i += 1
            out.append("</tbody></table></div>")
            continue
        if item:
            depth = 2 if item[1] else 1
            if len(stack) >= depth:
                close(depth)
                out.append("</li>")
            else:
                stack.append("ul" if item[2] == "-" else "ol")
                out.append(f"<{stack[-1]}>")
            out.append("<li>" + inline(item[3]))
        elif ln.startswith("## "):
            close()
            out.append(f"<h2>{inline(ln[3:])}</h2>")
        elif ln.strip():
            close()
            out.append(f"<p>{inline(ln)}</p>")
        i += 1
    close()
    return "\n".join(out)


def main():
    src, dst, headline = sys.argv[1:4]
    lines = open(src, encoding="utf-8").read().split("\n")
    start = next(i for i, l in enumerate(lines) if l.startswith("## Daily trend"))
    days = []
    for l in lines[start + 4:]:
        if not l.startswith("|"):
            break
        c = cells(l)
        days.append((c[0][5:], int(c[4]), float(c[5].rstrip("%"))))
    top = max(d[2] for d in days) or 1
    bars = "".join(f'<div class="day"><span>{d}</span><span><i style="width:{65 * p / top:.1f}%">'
                   f"</i>{p}% ({n})</span></div>" for d, n, p in days)
    title = "Storm Creek OCR report"
    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{title}</title>
<meta name="claude:search" content="Daily OCR accuracy report for purchase orders. Shows the accuracy trend, OCR error categories, the accounts with the most errors, a prioritized fix list and every non-accurate order from the latest day.">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600&amp;family=Space+Grotesk:wght@700&amp;display=swap">
<style>{CSS}</style></head><body>
<header class="band"><div class="in"><h1>{html.escape(headline)}</h1>
<p><b>OCR error rate by logged day</b> (number of orders with an OCR error)</p>{bars}</div></header>
<main class="band"><div class="in">{convert(lines[1:])}</div></main></body></html>"""
    with open(dst, "w", encoding="utf-8") as f:
        f.write(page)


if __name__ == "__main__":
    main()
