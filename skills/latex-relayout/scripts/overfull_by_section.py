#!/usr/bin/env python3
"""Attribute each Overfull \\hbox in out/book.log to the section file that caused it.

    python3 src/overfull_by_section.py            # summary
    python3 src/overfull_by_section.py --tsv      # file<TAB>pt<TAB>context

The log opens every section with `(./chNN/secMM.tex`, so the last opened file
before an Overfull message is the file to fix.
"""
from __future__ import annotations

import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "out" / "book.log"

OPEN = re.compile(r"\(\./(ch\d+/sec\d+)\.tex")
OVER = re.compile(r"Overfull \\hbox \(([\d.]+)pt too wide\)(?: in paragraph at lines| detected at lines?) (\d+)(?:-(\d+))?")


def main() -> None:
    tsv = "--tsv" in sys.argv
    raw = LOG.read_text(errors="ignore").splitlines()
    # TeX wraps its log at 79 columns, which splits "(./ch07/" from "sec03.tex"
    # and file names from their Overfull message; re-join those continuations.
    lines: list[str] = []
    for line in raw:
        if lines and len(lines[-1]) >= 78:
            lines[-1] += line
        else:
            lines.append(line)
    text = "\n".join(lines)
    per_file: dict[str, list[tuple[float, int, int]]] = defaultdict(list)
    current = "?"
    pos = 0
    events = []
    for m in OPEN.finditer(text):
        events.append((m.start(), "open", m.group(1)))
    for m in OVER.finditer(text):
        events.append((m.start(), "over", m))
    events.sort(key=lambda e: e[0])
    for _, kind, payload in events:
        if kind == "open":
            current = payload
        else:
            per_file[current].append((float(payload.group(1)), int(payload.group(2)), int(payload.group(3) or payload.group(2))))

    if tsv:
        for f in sorted(per_file):
            for pt, a, b in sorted(per_file[f], reverse=True):
                print(f"{f}\t{pt}\tlines {a}-{b}")
        return

    heavy = {f: [e for e in v if e[0] > 8.0] for f, v in per_file.items()}
    heavy = {f: v for f, v in heavy.items() if v}
    print(f"overfull boxes attributed: {sum(len(v) for v in per_file.values())} in {len(per_file)} sections")
    print(f"  > 8 pt: {sum(len(v) for v in heavy.values())} in {len(heavy)} sections")
    print(f"  > 20 pt: {sum(1 for v in per_file.values() for e in v if e[0] > 20)}")
    print()
    for f, v in sorted(heavy.items(), key=lambda kv: -max(e[0] for e in kv[1]))[:40]:
        worst = max(e[0] for e in v)
        print(f"  {f:18} {len(v):2} box(es) > 8pt, worst {worst:6.1f} pt")

    sizes = Counter()
    for v in per_file.values():
        for e in v:
            sizes[int(e[0] // 10) * 10] += 1
    print("\nbucket (pt):", dict(sorted(sizes.items())))


if __name__ == "__main__":
    main()
