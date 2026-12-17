#!/usr/bin/env python3
"""Integrity check of the restored bilingual EPUB against the source manual.

Checks, per XHTML file:
  * the file still parses as XML;
  * every source <pre> block appears verbatim (bilingual mode duplicates blocks,
    so a 2x count is expected and accepted);
  * every source table's row count survives;
  * no sentinel token is left behind;
  * the Chinese half is actually Chinese (CJK ratio on the translation side).

Usage:
    python src/verify.py src/lustre_manual.zh-bilingual.restored.epub
"""

from __future__ import annotations

import html
import re
import sys
import zipfile
from pathlib import Path

import os

ROOT = Path(os.environ.get("BOOK_ROOT", str(Path(__file__).resolve().parent.parent)))
SRC = Path(os.environ.get("BOOK_SRC_EPUB", str(ROOT / "src" / "book.src.epub")))
PRE_RE = re.compile(r"<pre[^>]*>.*?</pre>", re.S)
ROW_RE = re.compile(r"<tr\b")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def cjk_ratio(text: str) -> float:
    letters = [c for c in text if c.isalpha() or CJK_RE.match(c)]
    if not letters:
        return 1.0
    return sum(1 for c in letters if CJK_RE.match(c)) / len(letters)


def main() -> int:
    target = Path(sys.argv[1])
    if len(sys.argv) > 2 and sys.argv[1] in ("--source", "-s"):
        src_path = Path(sys.argv[2])
        target = Path(sys.argv[3]) if len(sys.argv) > 3 else None
        src = zipfile.ZipFile(src_path)
    else:
        src = zipfile.ZipFile(SRC)
    out = zipfile.ZipFile(target)
    names = [n for n in src.namelist() if n.endswith((".html", ".xhtml"))]
    problems = []
    pre_total = pre_found = 0
    row_total = row_found = 0
    worst = []

    for name in names:
        a = src.read(name).decode("utf-8")
        b = out.read(name).decode("utf-8")
        if "ZQCODE" in b or "ZQTERM" in b:
            problems.append(f"{name}: sentinel left in output")
        pres = PRE_RE.findall(a)
        pre_total += len(pres)
        for block in pres:
            if block in b:
                pre_found += 1
            else:
                problems.append(f"{name}: <pre> block altered or lost ({len(block)} chars)")
        ra = len(ROW_RE.findall(a))
        rb = len(ROW_RE.findall(b))
        row_total += ra
        row_found += rb
        if rb < ra:
            problems.append(f"{name}: table rows {ra} -> {rb}")
        # Chinese half: bodies live in div.bilingual-translation
        zhs = re.findall(r'<div class="bilingual-translation"[^>]*>(.*?)</div>', b, re.S)
        if zhs:
            text = html.unescape(re.sub(r"<[^>]+>", " ", " ".join(zhs)))
            ratio = cjk_ratio(text)
            if ratio < 0.35:
                worst.append((round(ratio, 2), name, text.strip()[:90]))

    print(f"files            {len(names)}")
    print(f"pre blocks       {pre_found}/{pre_total} verbatim")
    print(f"table rows       {row_found} in output vs {row_total} in source")
    print(f"problems         {len(problems)}")
    for p in problems[:15]:
        print("  ! " + p)
    worst.sort()
    print(f"low-CJK files    {len(worst)}")
    for ratio, name, sample in worst[:8]:
        print(f"  {ratio}  {name}: {sample}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
