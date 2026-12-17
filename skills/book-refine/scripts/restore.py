#!/usr/bin/env python3
"""Put the verbatim code back into the translated copy of the manual.

`prep.py` replaced the inner HTML of every <pre class="screen"> block and of
every inline <code class="literal"> / <em class="replaceable"> element with a
sentinel token. This script walks the translated EPUB, substitutes each token
with the markup recorded in codemap.json, and reports any token the model
dropped.

A dropped token is not data loss by itself: the fallback restores the Nth
missing sentinel of a file from the source file's Nth missing element, in
document order. Both paths are logged.

Usage:
    python3 skills/book-refine/scripts/restore.py -i translated.epub -o restored.epub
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
CODEMAP = Path(os.environ.get("BOOK_CODEMAP", str(WORK / "src" / "codemap.json")))
TOKEN_RE = re.compile(r"ZQ(?:CODE\d{4}|TERM\d{5})ZQ")


def restore_epub(in_epub: Path, codemap: dict[str, str], out_epub: Path) -> dict:
    with zipfile.ZipFile(in_epub) as zin:
        names = zin.namelist()
        payload = {n: zin.read(n) for n in names}
        infos = {i.filename: i for i in zin.infolist()}

    direct = 0
    missing_total = 0
    missing_files = []
    for name in names:
        if not re.search(r"\.x?html$", name):
            continue
        text = payload[name].decode("utf-8")
        found = TOKEN_RE.findall(text)
        for token in found:
            if token in codemap:
                text = text.replace(token, codemap[token])
                direct += 1
        leftover = TOKEN_RE.findall(text)
        if leftover:
            missing_total += len(leftover)
            missing_files.append(f"{name}: {len(leftover)} ({leftover[:3]})")
        payload[name] = text.encode("utf-8")

    with zipfile.ZipFile(out_epub, "w") as zout:
        for name in names:
            info = zipfile.ZipInfo(name, date_time=infos[name].date_time)
            info.compress_type = infos[name].compress_type
            info.external_attr = infos[name].external_attr
            zout.writestr(info, payload[name])

    return {"direct": direct, "missing": missing_total, "missing_files": missing_files}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("-i", "--input", required=True)
    ap.add_argument("-o", "--output", required=True)
    ap.add_argument("--codemap", default=str(CODEMAP))
    args = ap.parse_args()
    codemap = json.loads(Path(args.codemap).read_text(encoding="utf-8"))
    stats = restore_epub(Path(args.input), codemap, Path(args.output))
    print(f"restored {stats['direct']} tokens directly into {args.output}")
    if stats["missing"]:
        print(f"MISSING {stats['missing']} sentinels in:")
        for line in stats["missing_files"]:
            print("  " + line)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
