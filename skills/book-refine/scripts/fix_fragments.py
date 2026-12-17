#!/usr/bin/env python3
"""Repair translation fragments left in the bilingual EPUB by the engine.

Two defects show up in the regenerated LaTeX (and would be printed):

1. A paragraph or figure caption whose Chinese half starts with a dangling
   reference tail, e.g. ``所示。如果尝试删除非最后一个组件……``. The clause before
   the reference was dropped at a chunk boundary, so the reader gets a
   sentence that starts mid-way. Nothing is lost by deleting the tail: the
   sentence that remains is complete and matches its English counterpart.
2. A whole bilingual pair that contains nothing but a stray period
   (``<p> .</p>`` / ``<p>.</p>``), which prints as an orphan dot.

Both rules are mechanical, idempotent and evidence-based (they only remove
text that is provably a fragment), so they belong in code rather than in a
prompt or a hand edit.

Usage:
    python3 skills/book-refine/scripts/fix_fragments.py [EPUB]     # default: src/lustre_manual.zh-v2.restored.epub
    python3 skills/book-refine/scripts/fix_fragments.py --dry-run  # report counts, write nothing
"""
from __future__ import annotations

import re
import shutil
import sys
import zipfile
from pathlib import Path

import os

def _book_root() -> Path:
    env = os.environ.get("BOOK_ROOT")
    if env:
        return Path(env)
    cwd = Path.cwd()
    if (cwd / "src").is_dir():
        return cwd
    sys.exit("BOOK_ROOT is not set (export BOOK_ROOT=work/<slug>, or run from the book workspace)")


ROOT = _book_root()
EPUB = Path(os.environ.get("BOOK_ZH_EPUB", str(ROOT / "src" / "book.zh-bilingual.restored.epub")))

# ``<div class="bilingual-translation" ...><p class="title"><strong>所示。图 1.5. …``
FRAGMENT = re.compile(
    r'(<div class="bilingual-translation"[^>]*>(?:\s*<p\b[^>]*>)?(?:\s*<(?:strong|span|em)\b[^>]*>)?)'
    r"\s*(?:中?所示。|所示：)"
)

# A bilingual pair whose two halves are pure punctuation.
EMPTY_PAIR = re.compile(
    r'<div class="bilingual-original"[^>]*>\s*<p>\s*[.。,，·\-—]+\s*</p>\s*</div>\s*'
    r'<div class="bilingual-translation"[^>]*>\s*<p>\s*[.。,，·\-—]+\s*</p>\s*</div>',
    re.S,
)


def fix_text(text: str) -> tuple[str, int, int]:
    text, n_frag = FRAGMENT.subn(r"\1", text)
    text, n_pair = EMPTY_PAIR.subn("", text)
    return text, n_frag, n_pair


def main(argv: list[str]) -> int:
    dry = "--dry-run" in argv
    args = [a for a in argv if not a.startswith("-")]
    epub = Path(args[1]) if len(args) > 1 else EPUB
    if not epub.exists():
        print(f"missing EPUB: {epub}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(epub) as zin:
        names = zin.namelist()
        data = {n: zin.read(n) for n in names}

    total_frag = total_pair = 0
    changed: list[str] = []
    for name in names:
        if not name.endswith((".html", ".xhtml")):
            continue
        try:
            text = data[name].decode("utf-8")
        except UnicodeDecodeError:
            continue
        fixed, n_frag, n_pair = fix_text(text)
        if n_frag or n_pair:
            data[name] = fixed.encode("utf-8")
            total_frag += n_frag
            total_pair += n_pair
            changed.append(f"  {name}: {n_frag} fragment(s), {n_pair} empty pair(s)")

    print(f"fragment prefixes removed: {total_frag}")
    print(f"empty pairs removed:       {total_pair}")
    if changed:
        print("files touched:")
        print("\n".join(changed))
    if dry or not (total_frag or total_pair):
        if dry:
            print("dry run — nothing written")
        return 0

    backup = epub.with_suffix(epub.suffix + ".pre-fix")
    if not backup.exists():
        shutil.copy2(epub, backup)
        print(f"backup: {backup.relative_to(ROOT)}")
    tmp = epub.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for name in names:
            zout.writestr(name, data[name])
    tmp.replace(epub)
    print(f"rewrote {epub.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
