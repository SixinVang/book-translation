#!/usr/bin/env python3
"""Find headings whose bilingual-translation copy is still the English original.

A heading inside `div.bilingual-translation` that is byte-identical (whitespace
insensitive) to the same-tag heading in the sibling `div.bilingual-original` was
never translated. One-letter glossary headings (A, C, D ...) are ignored.
"""

import json
import os
import re
import xml.etree.ElementTree as ET
from collections import Counter

OEBPS = "build/epub/OEBPS"
HEADINGS = {"h1", "h2", "h3", "h4", "h5"}
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
WS_RE = re.compile(r"\s+")


def local(tag):
    return tag.rsplit("}", 1)[-1]


def classes(el):
    return set((el.get("class") or "").split())


def squash(s):
    return WS_RE.sub("", s)


def scan(path):
    root = ET.parse(path).getroot()
    out = []
    for par in root.iter():
        kids = list(par)
        for i, k in enumerate(kids):
            if local(k.tag) != "div" or "bilingual-original" not in classes(k):
                continue
            sib = None
            for nxt in kids[i + 1:]:
                if local(nxt.tag) == "div" and "bilingual-translation" in classes(nxt):
                    sib = nxt
                    break
            if sib is None:
                continue
            mirrored = {}
            for b in sib.iter():
                if local(b.tag) in HEADINGS:
                    mirrored.setdefault(local(b.tag), []).append(squash("".join(b.itertext())))
            for a in k.iter():
                tag = local(a.tag)
                if tag not in HEADINGS:
                    continue
                at = squash("".join(a.itertext()))
                if len(at) < 3 or CJK_RE.search(at):
                    continue
                if at in mirrored.get(tag, []):
                    out.append({"tag": tag, "text": " ".join("".join(a.itertext()).split())})
    return out


def main():
    files = sorted(f for f in os.listdir(OEBPS)
                   if f.endswith((".html", ".xhtml")) and f != "ix01.html")
    res = {}
    for f in files:
        hits = scan(os.path.join(OEBPS, f))
        if hits:
            res[f] = hits
    json.dump(res, open("out/audit/_epub_headings.json", "w"), ensure_ascii=False,
              indent=1)
    print("heading pairs left in English:", sum(len(v) for v in res.values()),
          "in", len(res), "files")
    for f, n in Counter({f: len(v) for f, v in res.items()}).most_common():
        print(f"{n:3d} {f}")


if __name__ == "__main__":
    main()
