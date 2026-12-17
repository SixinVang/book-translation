#!/usr/bin/env python3
"""Record provenance of the generated LaTeX, before the layout rewrite.

    python src/record_provenance.py           # writes math/positions.jsonl + crossrefs.jsonl

Two things are captured:

* every formula bitmap occurrence that the converter emitted as \\inlimg —
  image file, chapter, section, paragraph index and the surrounding sentence,
  so after the re-layout we can check the formula is still there (and now as
  real LaTeX);
* every cross reference in the running text (第 3.2 节 / Section 3.2 / 图 3.1 /
  Figure 3.1 / 表 5.1 / Table 5.1 / 第 7 章 / Chapter 7), because the re-layout
  renumbers nothing but can drop or duplicate the referenced object.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEX = ROOT / "tex"
MATH = ROOT / "math"

INLIMG = re.compile(r"\\inlimg\{([0-9.]+)\}\{([^}]+)\}")
XREF = re.compile(
    r"(第\s*\d+(?:\.\d+)?\s*[章节]|Section\s+\d+(?:\.\d+)?|"
    r"图\s*\d+(?:\.\d+)?|Figure\s+\d+(?:\.\d+)?|"
    r"表\s*\d+(?:\.\d+)?|Table\s+\d+(?:\.\d+)?|"
    r"第\s*\d+\s*章|Chapter\s+\d+)"
)


def section_id(path: Path) -> tuple[int, str]:
    ch = int(re.search(r"ch(\d+)", path.parent.name).group(1))
    return ch, path.stem


def plain(line: str) -> str:
    """Strip inline LaTeX commands so references like \\zhit{图 17.3} still match."""
    return re.sub(r"\\[a-zA-Z]+\*?\{?", "", line)


def scan(xrefs_only: bool = False):
    positions, xrefs = [], []
    for f in sorted(TEX.glob("ch*/*.tex")):
        ch, sec = section_id(f)
        para = 0
        for n, line in enumerate(f.read_text().splitlines(), 1):
            if line.startswith("\\begin{zhblock}") or line.startswith("\\begin{enblock}"):
                para += 1
            for m in INLIMG.finditer(line):
                positions.append({
                    "img": m.group(2), "height_pt": float(m.group(1)),
                    "chapter": ch, "section": sec, "para": para, "tex_line": n,
                    "file": str(f.relative_to(ROOT)),
                    "context": line.strip()[:200],
                })
            for m in XREF.finditer(plain(line)):
                xrefs.append({
                    "ref": m.group(1).strip(),
                    "chapter": ch, "section": sec, "para": para, "tex_line": n,
                    "file": str(f.relative_to(ROOT)),
                    "context": line.strip()[:200],
                })
    MATH.mkdir(exist_ok=True)
    if not xrefs_only:
        with (MATH / "positions.jsonl").open("w") as fh:
            for p in positions:
                fh.write(json.dumps(p, ensure_ascii=False) + "\n")
    with (MATH / "crossrefs.jsonl").open("w") as fh:
        for x in xrefs:
            fh.write(json.dumps(x, ensure_ascii=False) + "\n")
    imgs = {p["img"] for p in positions}
    print(f"formula occurrences {len(positions)} ({len(imgs)} unique images), "
          f"cross references {len(xrefs)}")


if __name__ == "__main__":
    import sys
    scan(xrefs_only="--xrefs-only" in sys.argv)
