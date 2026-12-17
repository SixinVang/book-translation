#!/usr/bin/env python3
r"""Mechanical normalisations that the phase-3 reviewers flagged book-wide.

  * table column specs `>{{\hsize=…\hsize…}}X` → `>{\hsize=…\hsize…}X`
    (the extra group makes \hsize and \RaggedRight local, so the weights are
    discarded and every X column renders equal-width)
  * Chinese cross references `第7章` / `第3.1节` / `第11–16章` → `第 7 章` /
    `第 3.1 节` / `第 11–16 章` (the book's dominant spaced form; ranges get an
    en dash)

Verbatim material (lstlisting) is never touched.

Usage: python3 src/normalise_mechanical.py [--dry-run]
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEX = ROOT / "tex"

BRACE = re.compile(r">\{\{\\hsize=([\d.]+)\\hsize([^}]*)\}\}X")
REF = re.compile(r"第\s?(\d+(?:\.\d+)?)(?:\s?[–—-]\s?(\d+(?:\.\d+)?))?\s?(章|节)")


def normalise_refs(text: str) -> str:
    def sub_ref(m: re.Match) -> str:
        start, end, unit = m.group(1), m.group(2), m.group(3)
        body = start if not end else f"{start}–{end}"
        return f"第 {body} {unit}"

    return REF.sub(sub_ref, text)


def process(text: str) -> tuple[str, dict[str, int]]:
    counts = {"brace": 0, "ref": 0}
    # split on lstlisting blocks so verbatim code is never rewritten
    parts = re.split(r"(\\begin\{lstlisting\}.*?\\end\{lstlisting\})", text, flags=re.S)
    out = []
    for part in parts:
        if part.startswith("\\begin{lstlisting}"):
            out.append(part)
            continue
        new = BRACE.sub(r">{\\hsize=\1\\hsize\2}X", part)
        counts["brace"] += len(BRACE.findall(part))
        new2 = normalise_refs(new)
        counts["ref"] += len(REF.findall(new))
        out.append(new2)
    return "".join(out), counts


def main() -> None:
    dry = "--dry-run" in sys.argv
    total = {"brace": 0, "ref": 0}
    touched = 0
    for f in sorted(TEX.glob("ch*/*.tex")):
        original = f.read_text()
        new, counts = process(original)
        if new != original:
            touched += 1
            for k in total:
                total[k] += counts[k]
            if not dry:
                f.write_text(new)
    print(("DRY RUN — " if dry else "") + f"files changed: {touched}")
    print(f"  column specs fixed: {total['brace']}")
    print(f"  cross references normalised: {total['ref']}")


if __name__ == "__main__":
    main()
