#!/usr/bin/env python3
"""Find pages whose text is drawn in white (invisible) — a colour-stack leak.

For each page, convert to SVG with pdftocairo and count text groups whose fill is
100%/100%/100%. White glyph runs mean the current colour was white when the text
was shipped: the text is in the PDF but cannot be seen.
"""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path

pdf = Path(sys.argv[1] if len(sys.argv) > 1 else "out/book.pdf")
first = int(sys.argv[2]) if len(sys.argv) > 2 else 1
last = int(sys.argv[3]) if len(sys.argv) > 3 else 10_000
out = Path(sys.argv[4]) if len(sys.argv) > 4 else Path("out/white_text_pages.txt")

info = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout
pages = int(re.search(r"^Pages:\s+(\d+)", info, re.M).group(1))
last = min(last, pages)
WHITE = re.compile(r'<g fill="rgb\(100%, 100%, 100%\)"[^>]*>\s*<use')
bad = []
with tempfile.TemporaryDirectory() as td:
    for pg in range(first, last + 1):
        svg = Path(td) / f"p{pg}.svg"
        subprocess.run(["pdftocairo", "-svg", "-f", str(pg), "-l", str(pg), str(pdf), str(svg)],
                       capture_output=True)
        if not svg.exists():
            continue
        n = len(WHITE.findall(svg.read_text(encoding="utf-8", errors="ignore")))
        if n:
            bad.append((pg, n))
out.write_text("\n".join(f"{p}\t{n}" for p, n in bad) + "\n")
print(f"scanned {first}..{last} of {pages} pages; pages with white text: {len(bad)}")
for p, n in bad[:40]:
    print(f"  page {p}: {n} white runs")
