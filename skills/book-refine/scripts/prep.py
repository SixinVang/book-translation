#!/usr/bin/env python3
"""Protect verbatim code in the Lustre manual EPUB before translation.

The DocBook build of the manual carries 1294 <pre class="screen"> blocks plus
~5,700 inline <code class="literal"> / <em class="replaceable"> elements, and
they nest (<code><em><code>…</code></em></code>). If they reach the LLM as plain
text the model rewrites commands and option names, and the tag placeholders
nested inside them are lost.

This pass replaces their *inner* HTML with an opaque sentinel, records the
original bytes in codemap.json, and repacks the EPUB. `restore.py` puts the
original markup back into the translated copy.

Nesting is resolved by depth-counting the element's own tag name, not by a
non-greedy regex: `<code class="literal"><em class="replaceable"><code>addr
</code></em></code>` must lose all of its inner markup in one sentinel.

Usage:
    python3 skills/book-refine/scripts/prep.py            # -> src/lustre_manual.protected.epub + codemap.json
    python3 skills/book-refine/scripts/prep.py --check    # prep + restore a fresh copy, assert round-trip
"""

from __future__ import annotations

import argparse
import json
import re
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


WORK = _book_root()
SRC_EPUB = Path(os.environ.get("BOOK_SRC_EPUB", str(WORK / "src" / "book.src.epub")))
OUT_EPUB = Path(os.environ.get("BOOK_PROTECTED_EPUB", str(WORK / "src" / "book.protected.epub")))
CODEMAP = Path(os.environ.get("BOOK_CODEMAP", str(WORK / "src" / "codemap.json")))

OPEN_RE = re.compile(r"<(pre|code|em)((?:\s[^>]*)?)>")
CLASS_FROZEN = {
    "pre": ("screen", "programlisting"),
    "code": ("literal", "code", "prompt", "varname"),
    "em": ("replaceable", "lineannotation"),
}
CLASS_RE = re.compile(r'class="([^"]*)"')

PRE_TOKEN = "ZQCODE{n:04d}ZQ"
INLINE_TOKEN = "ZQTERM{n:05d}ZQ"


def find_close(text: str, start: int, tag: str) -> int:
    """Index of the '>' that closes the element opened before ``start``."""
    pat = re.compile(r"<%s(?:\s[^>]*)?>|</%s\s*>" % (tag, tag))
    depth = 1
    for m in pat.finditer(text, start):
        tok = m.group(0)
        if tok.startswith("</"):
            depth -= 1
            if depth == 0:
                return m.end()
        elif not tok.rstrip().endswith("/>"):
            depth += 1
    raise ValueError(f"unclosed <{tag}> at {start}")


def is_frozen(tag: str, attrs: str) -> bool:
    m = CLASS_RE.search(attrs)
    if not m:
        return False
    classes = set(m.group(1).split())
    return bool(classes & set(CLASS_FROZEN[tag]))


def prep_html(text: str, codemap: dict, counters: dict) -> str:
    out: list[str] = []
    pos = 0
    while True:
        m = OPEN_RE.search(text, pos)
        if not m:
            out.append(text[pos:])
            break
        tag, attrs = m.group(1), m.group(2) or ""
        if not is_frozen(tag, attrs):
            out.append(text[pos:m.end()])
            pos = m.end()
            continue
        if m.group(0).rstrip().endswith("/>"):
            out.append(text[pos:m.end()])
            pos = m.end()
            continue
        end = find_close(text, m.end(), tag)
        close_start = text.rindex("</", m.end(), end)
        inner = text[m.end():close_start]
        if tag == "pre":
            counters["pre"] += 1
            token = PRE_TOKEN.format(n=counters["pre"])
        else:
            counters["inline"] += 1
            token = INLINE_TOKEN.format(n=counters["inline"])
        codemap[token] = inner
        out.append(text[pos:m.end()])
        out.append(token)
        pos = close_start
    return "".join(out)


def run(check: bool = False) -> int:
    if not SRC_EPUB.exists():
        print(f"missing {SRC_EPUB}", file=sys.stderr)
        return 2
    codemap: dict[str, str] = {}
    counters = {"pre": 0, "inline": 0}

    with zipfile.ZipFile(SRC_EPUB) as zin:
        names = zin.namelist()
        payload = {n: zin.read(n) for n in names}
        infos = {i.filename: i for i in zin.infolist()}

    for name in names:
        if not re.search(r"\.x?html$", name):
            continue
        raw = payload[name].decode("utf-8")
        payload[name] = prep_html(raw, codemap, counters).encode("utf-8")

    with zipfile.ZipFile(OUT_EPUB, "w") as zout:
        for name in names:
            info = zipfile.ZipInfo(name, date_time=infos[name].date_time)
            info.compress_type = infos[name].compress_type
            info.external_attr = infos[name].external_attr
            zout.writestr(info, payload[name])
    CODEMAP.write_text(json.dumps(codemap, ensure_ascii=False), encoding="utf-8")
    print(f"protected epub: {OUT_EPUB}")
    print(f"pre blocks frozen: {counters['pre']}, inline elements frozen: {counters['inline']}")
    print(f"codemap: {CODEMAP} ({len(codemap)} entries)")

    if not check:
        return 0

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from restore import restore_epub  # noqa: E402

    tmp = Path(os.environ.get("BOOK_TMP", str(WORK / "src"))) / "_roundtrip.epub"
    stats = restore_epub(OUT_EPUB, json.loads(CODEMAP.read_text(encoding="utf-8")), tmp)
    ok = True
    with zipfile.ZipFile(SRC_EPUB) as a, zipfile.ZipFile(tmp) as b:
        for name in names:
            if not re.search(r"\.x?html$", name):
                continue
            if a.read(name) != b.read(name):
                ok = False
                print(f"ROUND-TRIP MISMATCH: {name}")
    tmp.unlink()
    print(f"round-trip: {'identical' if ok else 'FAILED'} ({stats})")
    return 0 if ok else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="verify prep+restore round-trip")
    ap.add_argument("-i", "--input", default=str(SRC_EPUB))
    ap.add_argument("-o", "--output", default=str(OUT_EPUB))
    ap.add_argument("--codemap", default=str(CODEMAP))
    args = ap.parse_args()
    SRC_EPUB, OUT_EPUB, CODEMAP = Path(args.input), Path(args.output), Path(args.codemap)
    raise SystemExit(run(check=args.check))
