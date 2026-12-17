#!/usr/bin/env python3
"""Regenerate tex/back_index.tex from the EPUB index.

The generator's `render_index` only walked the direct children of the first
container div, so every entry of `Index.xhtml` (26 heads, ~1500 entries) was
skipped and the book shipped an empty index.

Locators are deliberately dropped: the EPUB page numbers belong to the print
edition's pagination and do not map to this LaTeX build (the EPUB anchors are
not carried over). The index is therefore a bilingual term index, grouped under
the source's own heads (Symbols, A–Z), Chinese first with the English source in
grey — the same bilingual convention as the body.

Usage: python3 src/rebuild_index.py [--dry-run]
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from lxml import etree

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "build" / "epub" / "OEBPS" / "Text" / "Index.xhtml"
OUT = ROOT / "tex" / "back_index.tex"

ESC = {"&": r"\&", "%": r"\%", "#": r"\#", "_": r"\_", "$": r"\$",
       "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}


def esc(s: str) -> str:
    return "".join(ESC.get(c, c) for c in s)


def ws(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def text_of(el) -> str:
    """Entry text without the page-number anchors."""
    parts = [el.text or ""]
    for ch in el:
        if ch.tag == "a":
            parts.append(" ")
        else:
            parts.append("".join(ch.itertext()))
        parts.append(ch.tail or "")
    t = ws("".join(parts))
    # removing the page anchors leaves the separators behind: "actions ,"
    t = re.sub(r"\s*[,，;；]+\s*$", "", t)
    t = re.sub(r"\s+([,，;；])", r"\1", t)
    return t


def main() -> None:
    dry = "--dry-run" in sys.argv
    tree = etree.parse(str(SRC), etree.XMLParser(recover=True, huge_tree=True))
    for el in tree.iter():
        if isinstance(el.tag, str) and el.tag.startswith("{"):
            el.tag = etree.QName(el).localname

    out = ["\\bimatter{索引}{Index}\n", "\\begin{multicols}{2}\\small\n"]
    heads = entries = 0
    for section in tree.iter("section"):
        head_zh = ""
        for d in section.iter("div"):
            if "bilingual-translation" not in (d.get("class") or ""):
                continue
            p = d.find(".//p[@class='index-section-head']")
            if p is not None:
                head_zh = ws("".join(p.itertext()))
                break
        if head_zh:
            out.append("\\indexhead{\\idxbodyfont %s}\n" % esc(head_zh))
            heads += 1
        for li in section.iter("li"):
            zh = en = ""
            level = 1
            for p in li.iter("p"):
                cls = p.get("class") or ""
                if "index-level" not in cls:
                    continue
                txt = text_of(p)
                if not txt:
                    continue
                parent_cls = p.getparent().get("class") or ""
                if "bilingual-translation" in parent_cls and not zh:
                    zh = txt
                    level = 2 if "index-level-2" in cls else 1
                elif "bilingual-original" in parent_cls and not en:
                    en = txt
            if not zh and not en:
                continue
            if zh and en and zh == en:
                en = ""
            body = esc(zh or en)
            if en and zh:
                # the English source is set in the same colour, in parentheses:
                # an inline \color group right after CJK on these pages produced
                # glyphs that some viewers dropped, so no colour switch here
                body += "（%s）" % esc(en)
            out.append("{\\idxbodyfont\\footnotesize %s%s\\par}\n" % ("\\quad " if level == 2 else "", body))
            entries += 1
    out.append("\\end{multicols}\n")
    text = "".join(out)
    if dry:
        print(f"DRY RUN — heads: {heads}, entries: {entries}, bytes: {len(text)}")
        return
    OUT.write_text(text)
    print(f"wrote {OUT}: {heads} heads, {entries} entries, {len(text)} bytes")


if __name__ == "__main__":
    main()
