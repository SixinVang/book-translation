#!/usr/bin/env python3
"""Emit aligned source/translation JSON for scripts/review_translation.py.

Only prose blocks are reviewed (paragraphs and list items), not headings or
tables. LaTeX inside code spans is degraded to plain text so the reviewers read
the same sentence a reader does.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import os

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "latex-relayout" / "adapters"))
from md2tex import parse  # noqa: E402

BOOK_ROOT = Path(os.environ.get("BOOK_ROOT", str(Path(__file__).resolve().parents[3])))
ROOT = BOOK_ROOT / "src"
OUT = BOOK_ROOT / "out"
OUT.mkdir(parents=True, exist_ok=True)

TEX = [
    (re.compile(r"\\text\{([^{}]*)\}"), r"\1"),
    (re.compile(r"\\mathbf\{1\}"), "1"),
    (re.compile(r"\\frac\{([^{}]*)\}\{([^{}]*)\}"), r"(\1)/(\2)"),
    (re.compile(r"\\times"), "×"),
    (re.compile(r"\\cdot"), "·"),
    (re.compile(r"\\ge"), "≥"),
    (re.compile(r"\\le"), "≤"),
    (re.compile(r"\\dots"), "…"),
    (re.compile(r"\\infty"), "∞"),
    (re.compile(r"\\in(?![a-z])"), "∈"),
    (re.compile(r"\\sum_\{([^{}]*)\}"), r"∑_{\1}"),
    (re.compile(r"\\sum"), "∑"),
    (re.compile(r"\\,"), " "),
    (re.compile(r"\\%"), "%"),
]


def degrade(text: str) -> str:
    def math(m: re.Match) -> str:
        s = m.group(1)
        for pat, rep in TEX:
            s = pat.sub(rep, s)
        return "[[" + s.strip() + "]]"
    s = re.sub(r"`([^`]*)`", math, text)
    s = re.sub(r"\[([^\]]*)\]\(([^)\s]+)\)", r"\1 (\2)", s)
    return s


def main() -> int:
    en = parse((ROOT / "book.en.md").read_text(encoding="utf-8"))
    zh = parse((ROOT / "book.zh.md").read_text(encoding="utf-8"))
    if len(en) != len(zh):
        sys.exit(f"block mismatch {len(en)} {len(zh)}")
    rows = []
    for i, (a, b) in enumerate(zip(en, zh)):
        if a.kind == "p" and not (a.text.startswith("`") and a.text.endswith("`")):
            rows.append({"id": f"b{i}", "source": degrade(a.text), "translation": b.text})
        elif a.kind in ("ul", "ol"):
            if len(a.items) != len(b.items):
                sys.exit(f"list mismatch at {i}")
            for j, (x, y) in enumerate(zip(a.items, b.items)):
                rows.append({"id": f"b{i}.{j}", "source": degrade(x), "translation": y})
    (OUT / "en.json").write_text(
        json.dumps([{"id": r["id"], "source": r["source"]} for r in rows], ensure_ascii=False, indent=1),
        encoding="utf-8")
    (OUT / "zh.json").write_text(
        json.dumps([{"id": r["id"], "translation": r["translation"]} for r in rows], ensure_ascii=False, indent=1),
        encoding="utf-8")
    print(f"{len(rows)} passages -> out/en.json out/zh.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
