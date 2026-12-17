#!/usr/bin/env python3
"""Hoist the content out of DocBook `versionbox` divs before translation.

Every "Introduced in Lustre 2.x" box in this manual wraps a whole `<section>` or
`<note>` inside `<div class="versionbox"><span class="versioncontent">…`. The
translator aligns a bilingual pair per *block*, and a box that contains a whole
section defeats that: the Chinese half comes back shredded (the `9.1` heading of
chapter 9 came back as `9.1. 通过 lnetctl`), and 262 blocks lost their
translation entirely.

This pass rewrites the structure so the engine only ever sees normal blocks:

    <div class="versionbox">            <div class="versionstamp">
      <bilingual-…><span class=versionlabel>..</span></..>   -> one small badge
      <bilingual-…><span class=versioncontent><section/></span></..>
                                        <section/>  (hoisted, unwrapped)

The generator renders `versionstamp` as a compact `\versionstamp{zh}{en}` marker,
so no tcolorbox spans pages any more (that box was also the cause of the two
white-text pages).

Usage: python3 skills/book-refine/scripts/flatten.py            # -> src/lustre_manual.flat.epub
       python3 skills/book-refine/scripts/flatten.py --check    # structure invariants afterwards
"""

from __future__ import annotations

import argparse
import copy
import re
import sys
import zipfile
from pathlib import Path

from lxml import etree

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
SRC = Path(os.environ.get("BOOK_PROTECTED_EPUB", str(WORK / "src" / "book.protected.epub")))
OUT = Path(os.environ.get("BOOK_FLAT_EPUB", str(WORK / "src" / "book.flat.epub")))
NS = "http://www.w3.org/1999/xhtml"


def cls(el) -> list[str]:
    return (el.get("class") or "").split()


def local(el) -> str:
    return etree.QName(el).localname


def flatten_tree(root) -> int:
    """Rewrite every versionbox in place; return the number rewritten."""
    count = 0
    for box in [e for e in root.iter() if "versionbox" in cls(e)]:
        parent = box.getparent()
        if parent is None:
            continue
        idx = parent.index(box)
        stamp = parent.makeelement(f"{{{NS}}}div", {})
        stamp.set("class", "versionstamp")
        hoisted = []
        for child in list(box):
            c = cls(child)
            if "bilingual-original" in c or "bilingual-translation" in c:
                for sub in child.iter():
                    if "versionlabel" in cls(sub):
                        stamp.append(copy.deepcopy(child))
                        break
                else:
                    for sub in child.iter():
                        if "versioncontent" in cls(sub):
                            for block in list(sub):
                                if isinstance(block.tag, str):
                                    hoisted.append(block)
                            break
                    else:
                        hoisted.append(child)
            elif "versionlabel" in cls(child):
                stamp.append(copy.deepcopy(child))
            elif "versioncontent" in cls(child):
                for block in list(child):
                    if isinstance(block.tag, str):
                        hoisted.append(block)
            else:
                hoisted.append(child)
        parent.remove(box)
        parent.insert(idx, stamp)
        for k, block in enumerate(hoisted):
            parent.insert(idx + 1 + k, block)
        count += 1
    return count


def main() -> int:
    with zipfile.ZipFile(SRC) as zin:
        names = zin.namelist()
        payload = {n: zin.read(n) for n in names}
        infos = {i.filename: i for i in zin.infolist()}

    total = 0
    for name in names:
        if not name.endswith((".html", ".xhtml")):
            continue
        root = etree.fromstring(payload[name])
        n = flatten_tree(root)
        if n:
            total += n
            payload[name] = etree.tostring(root, encoding="utf-8", xml_declaration=True)

    with zipfile.ZipFile(OUT, "w") as zout:
        for name in names:
            info = zipfile.ZipInfo(name, date_time=infos[name].date_time)
            info.compress_type = infos[name].compress_type
            info.external_attr = infos[name].external_attr
            zout.writestr(info, payload[name])
    print(f"flattened {total} versionbox div(s) -> {OUT}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("-i", "--input", default=str(SRC))
    ap.add_argument("-o", "--output", default=str(OUT))
    ap.add_argument("--check", action="store_true")
    args, _ = ap.parse_known_args()
    SRC, OUT = Path(args.input), Path(args.output)
    if args.check:
        target = OUT if OUT.exists() else SRC
        boxes = stamps = 0
        with zipfile.ZipFile(target) as z:
            for n in z.namelist():
                if not n.endswith((".html", ".xhtml")):
                    continue
                root = etree.fromstring(z.read(n))
                for el in root.iter():
                    c = el.get("class") if isinstance(el.tag, str) else None
                    if not c:
                        continue
                    if "versionbox" in c.split():
                        boxes += 1
                    if "versionstamp" in c.split():
                        stamps += 1
        print(f"check {target}: versionbox={boxes} versionstamp={stamps}")
        if boxes:
            print("FAIL: nested versionbox remains in output")
            raise SystemExit(1)
        raise SystemExit(0)
    raise SystemExit(main())
