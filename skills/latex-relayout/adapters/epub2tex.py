#!/usr/bin/env python3
"""EPUB (bilingual zh/en) -> LaTeX sections converter for the latex-relayout workflow.

Usage:
  python src/epub2tex.py gen      # build tex/chNN/secMM.tex + book.tex
  python src/epub2tex.py stats    # chapter/section report
  python src/epub2tex.py sample   # build sample/sample.tex (style specimen)
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import zipfile
from pathlib import Path

from lxml import etree
from PIL import Image

# Path-only adaptation: BOOK_ROOT (per-book work dir) and BOOK_EPUB come from env.
import os as _os
ROOT = Path(_os.environ.get("BOOK_ROOT", str(Path(__file__).resolve().parent.parent)))
EPUB = Path(_os.environ.get("BOOK_EPUB", str(ROOT / "src" / "book.zh-bilingual.restored.epub")))
BUILD = ROOT / "build"
SRC = BUILD / "epub"
TEX = ROOT / "tex"
IMG = ROOT / "images"
IMAGE_SCALE = 3  # upscale factor for tiny (inline math) images

# ---------------------------------------------------------------------------
# EPUB extraction
# ---------------------------------------------------------------------------


def ensure_extracted() -> Path:
    import hashlib
    sha = hashlib.sha256(EPUB.read_bytes()).hexdigest() if EPUB.exists() else ""
    marker = SRC / ".done"
    if marker.exists() and marker.read_text().strip() == sha:
        return SRC
    if SRC.exists():
        shutil.rmtree(SRC)
    SRC.mkdir(parents=True)
    with zipfile.ZipFile(EPUB) as z:
        z.extractall(SRC)
    marker.write_text(sha)
    return SRC


def prepare_images() -> dict:
    """Copy images, upscale tiny inline formula images, return size table."""
    ensure_extracted()
    IMG.mkdir(parents=True, exist_ok=True)
    sizes = {}
    for p in sorted((SRC / "OEBPS" / "Images").iterdir()):
        if p.suffix.lower() not in {".png", ".jpg", ".jpeg", ".gif"}:
            continue
        dst = IMG / p.name
        try:
            im = Image.open(p)
        except Exception:
            shutil.copy2(p, dst)
            continue
        w, h = im.size
        sizes[p.name] = [w, h]
        if max(w, h) < 120:  # inline formula / symbol bitmap
            im = im.convert("RGBA")
            im = im.resize((w * IMAGE_SCALE, h * IMAGE_SCALE), Image.LANCZOS)
            if dst.suffix.lower() in {".jpg", ".jpeg"}:
                im.convert("RGB").save(dst, quality=95)
            else:
                im.save(dst)
        else:
            shutil.copy2(p, dst)
    (ROOT / "images" / "sizes.json").write_text(json.dumps(sizes, indent=0))
    return sizes


# ---------------------------------------------------------------------------
# XML helpers
# ---------------------------------------------------------------------------

WS = re.compile(r"\s+")


def cls(el) -> list[str]:
    return (el.get("class") or "").split()


def is_orig(el) -> bool:
    return isinstance(el.tag, str) and "bilingual-original" in cls(el)


def is_trans(el) -> bool:
    return isinstance(el.tag, str) and "bilingual-translation" in cls(el)


def kids(el) -> list:
    return [c for c in el if isinstance(c.tag, str)]


def raw_text(el) -> str:
    return WS.sub(" ", "".join(el.itertext())).strip()


def norm(s: str) -> str:
    s = WS.sub(" ", s).strip()
    return re.sub(r"[，。,.;；:：!！?？\s]", "", s)


def unwrap(el):
    """A pair side is often <div><p>..</p></div> — return the single block child."""
    ks = kids(el)
    while len(ks) == 1 and ks[0].tag in ("div", "p") and not is_orig(ks[0]) and not is_trans(ks[0]):
        el = ks[0]
        ks = kids(el)
    return el


HEAD_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}


def is_figref(el) -> bool:
    h = heading_of(el)
    if h is not None:
        return False
    for c in el.iter():
        if isinstance(c.tag, str) and "packt_figref" in cls(c):
            return True
    return False


def heading_of(el):
    if el.tag in HEAD_TAGS:
        return el
    for c in el.iter():
        if isinstance(c.tag, str) and c.tag in HEAD_TAGS:
            return c
    return None


def strip_num(text: str):
    m = re.match(r"^(\d+(?:\.\d+)*)\.?\s+(.*)$", text, re.S)
    if m:
        return m.group(1), m.group(2).strip()
    return "", text.strip()


def ws_clean(text: str) -> str:
    text = WS.sub(" ", text).strip()
    text = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", text)
    return text


def clean_heading(text: str) -> str:
    text = WS.sub(" ", text).strip()
    # remove spaces between CJK characters introduced by markup splitting
    text = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", text)
    return text


# ---------------------------------------------------------------------------
# LaTeX escaping and inline rendering
# ---------------------------------------------------------------------------

ESC = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_\allowbreak{}",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
    "<": r"\textless{}",
    ">": r"\textgreater{}",
}


def esc(s: str) -> str:
    for junk in ("<TRANLATION>", "</TRANLATION>", "<TRANSLATION>", "</TRANSLATION>"):
        s = s.replace(junk, "")
    s = s.replace("\u00a0", "~").replace("\u2011", "-").replace("\u200b", "")
    return "".join(ESC.get(ch, ch) for ch in s)


class Ctx:
    def __init__(self, sizes, base="OEBPS/Text/"):
        self.sizes = sizes
        self.base = base
        self.lang = "zh"   # current side being rendered: zh | en

    # -- inline ---------------------------------------------------------
    def inline(self, el) -> str:
        out = [esc(el.text or "")]
        for c in el:
            if not isinstance(c.tag, str):
                continue
            out.append(self.inline_node(c))
            out.append(esc(c.tail or ""))
        return "".join(out)

    def inline_node(self, c) -> str:
        tag = c.tag
        c_ = cls(c)
        if tag == "img":
            return self.image(c)
        if tag == "a":
            inner = self.inline(c)
            href = c.get("href") or ""
            if not inner.strip():
                return ""  # bookmark anchor only
            if href.startswith("http") and "url" in c_:
                return r"\href{%s}{%s}" % (href.replace("%", r"\%"), inner)
            return inner
        if tag == "span":
            return self.inline(c)
        if tag == "em" or tag == "i":
            if self.lang == "zh":
                return r"\zhit{%s}" % self.inline(c)
            return r"\emph{%s}" % self.inline(c)
        if tag == "strong" or tag == "b":
            if "keyWord" in c_:
                return r"\kw{%s}" % self.inline(c)
            return r"\screenkw{%s}" % self.inline(c)
        if tag == "code":
            inner = esc("".join(c.itertext()))
            return r"\code{%s}" % inner
        if tag == "sub":
            return r"\textsubscript{%s}" % self.inline(c)
        if tag == "sup":
            return r"\textsuperscript{%s}" % self.inline(c)
        if tag == "br":
            return r"\newline{}"
        if tag == "figure":
            return ""  # handled at block level
        if tag in ("ul", "ol"):
            return ""  # handled at block level
        return self.inline(c)

    def image(self, el) -> str:
        src = el.get("src") or ""
        name = os.path.basename(src)
        w, h = self.sizes.get(name, [16, 16])
        # natural size in the EPUB: 96 dpi -> pt
        hpt = max(4.0, round(h * 0.75, 1))
        return r"\inlimg{%s}{%s}" % (hpt, name)

    # -- blocks ---------------------------------------------------------
    def block(self, el, *, zh: bool) -> str:
        tag = el.tag
        c_ = cls(el)
        env = "zhblock" if zh else "enblock"
        prev = self.lang
        self.lang = "zh" if zh else "en"
        try:
            return self._block(el, zh, env)
        finally:
            self.lang = prev

    def _block(self, el, zh, env):
        tag = el.tag
        c_ = cls(el)
        if tag in HEAD_TAGS:
            return ""  # headings are emitted separately
        if tag == "p" or (tag == "div" and not (set(cls(el)) & {"note", "packt_tip", "note-one", "packt_tip-one"})):
            body = self.inline(el)
            if not body.strip():
                return ""
            if "packt_figref" in c_:
                return ""  # figure captions handled with the figure
            return "\\begin{%s}%s\\end{%s}\n" % (env, body, env)
        if tag in ("ul", "ol"):
            return self.list_block(el, zh=zh)
        if tag == "pre":
            return ""  # code emitted once from the original side
        if tag == "figure":
            return ""
        if tag == "table":
            return ""
        if tag == "div":
            out = []
            for c in kids(el):
                out.append(self.block(c, zh=zh))
            return "".join(out)
        if tag == "section":
            out = []
            for c in kids(el):
                out.append(self.block(c, zh=zh))
            return "".join(out)
        return ""

    # -- list helpers ---------------------------------------------------
    _BLOCK_TAGS = {"div", "p", "ul", "ol", "table", "figure", "pre",
                   "h1", "h2", "h3", "h4", "h5", "h6"}

    def _is_block_child(self, c) -> bool:
        if not isinstance(c.tag, str):
            return False
        if c.tag in self._BLOCK_TAGS:
            return True
        return c.tag == "math" and c.get("display") == "block"

    def _is_equation_block(self, c) -> bool:
        if not isinstance(c.tag, str):
            return False
        if c.tag == "div" and "informalEquation" in cls(c):
            return True
        return c.tag == "math" and c.get("display") == "block"

    def _split_slots(self, side):
        """Split a bilingual side into inline slots around block children.

        Returns (slots, blocks) where len(slots) == len(blocks) + 1.
        Each slot is a list of inline nodes and ("text", tail) tuples.
        """
        slots = [[]]
        blocks = []
        if side.text and side.text.strip():
            slots[-1].append(("text", side.text))
        for c in side:
            if not isinstance(c.tag, str):
                continue
            if self._is_block_child(c):
                blocks.append(c)
                slots.append([])
            else:
                slots[-1].append(c)
            if c.tail and c.tail.strip():
                slots[-1].append(("text", c.tail))
        return slots, blocks

    def _render_inline_parts(self, parts, zh: bool) -> str:
        prev = self.lang
        self.lang = "zh" if zh else "en"
        out = []
        try:
            for p in parts:
                if isinstance(p, tuple) and p and p[0] == "text":
                    out.append(esc(p[1]))
                elif isinstance(p, str):
                    out.append(esc(p))
                else:
                    out.append(self.inline_node(p))
        finally:
            self.lang = prev
        return "".join(out).strip()

    def _render_inline_element(self, el, zh: bool) -> str:
        prev = self.lang
        self.lang = "zh" if zh else "en"
        try:
            return self.inline(el).strip()
        finally:
            self.lang = prev

    @staticmethod
    def _cmp_tex(s: str) -> str:
        s = re.sub(r"\\[A-Za-z]+\*?", "", s)
        return re.sub(r"[\s{}]", "", s)

    def _equation_latex(self, el) -> str:
        if el.tag == "div" and "informalEquation" in cls(el):
            return self.equation_block(el)
        return self.block(el, zh=True)

    def _pair_block(self, o_blk, t_blk):
        """Pair one block from original(en) and translation(zh); return pieces."""
        if self._is_equation_block(o_blk) or self._is_equation_block(t_blk):
            src = o_blk if self._is_equation_block(o_blk) else t_blk
            return [("raw", self._equation_latex(src))]
        if o_blk.tag in ("ul", "ol") and t_blk.tag in ("ul", "ol"):
            o_items = [c for c in kids(o_blk) if c.tag == "li"]
            t_items = [c for c in kids(t_blk) if c.tag == "li"]
            if len(o_items) == len(t_items) and o_items:
                env = "itemize" if o_blk.tag == "ul" else "enumerate"
                out = ["\\begin{%s}\n" % env]
                for oi, ti in zip(o_items, t_items):
                    out.append(self._render_item_pieces(self._pair_sides(oi, ti)))
                out.append("\\end{%s}\n" % env)
                return [("raw", "".join(out))]
            zh_list = self.list_block(t_blk, zh=True)
            en_list = self.list_block(o_blk, zh=False)
            pieces = []
            if zh_list.strip():
                pieces.append(("raw", zh_list))
            if en_list.strip():
                pieces.append(("raw", "\\begin{enblock}%s\\end{enblock}\n" % en_list))
            return pieces
        if o_blk.tag == "p" and t_blk.tag == "p":
            zh = self._render_inline_element(t_blk, True)
            en = self._render_inline_element(o_blk, False)
            return [("inline", zh, en)]
        if o_blk.tag == "div" and t_blk.tag == "div":
            return self._pair_sides(o_blk, t_blk)
        zh = self._render_inline_element(t_blk, True)
        en = self._render_inline_element(o_blk, False)
        return [("inline", zh, en)]

    def _pair_sides(self, o_side, t_side):
        """Pair a bilingual original(en) / translation(zh) pair of elements.

        Emits inline slots as bilingual pieces and block children once/paired,
        preserving document order. Display equations are emitted once from the
        original side (never duplicated inside the translation copy).
        """
        o_slots, o_blocks = self._split_slots(o_side)
        t_slots, t_blocks = self._split_slots(t_side)
        pieces = []
        if len(o_blocks) != len(t_blocks):
            # Fallback: keep order but do not duplicate display equations.
            zh_tex = self._render_inline_element(t_side, True)
            en_tex = self._render_inline_element(o_side, False)
            return [("inline", zh_tex, en_tex)]
        for i in range(len(o_blocks) + 1):
            zh = self._render_inline_parts(t_slots[i], True)
            en = self._render_inline_parts(o_slots[i], False)
            if zh or en:
                pieces.append(("inline", zh, en))
            if i < len(o_blocks):
                pieces.extend(self._pair_block(o_blocks[i], t_blocks[i]))
        return pieces

    def _render_item_pieces(self, pieces):
        out = []
        first = True
        for piece in pieces:
            kind = piece[0]
            if kind == "inline":
                zh, en = piece[1], piece[2]
                if not (zh or en).strip():
                    continue
                if self._cmp_tex(zh) == self._cmp_tex(en) and zh:
                    body = zh
                    if first:
                        out.append("\\item %s\n" % body)
                    else:
                        out.append("\\begin{zhblock}%s\\end{zhblock}\n" % body)
                else:
                    if first:
                        out.append("\\item \\bili{%s}{%s}\n" % (zh, en))
                    else:
                        out.append("\\bili{%s}{%s}\n" % (zh, en))
                first = False
            elif kind == "mono":
                tex = piece[1]
                if not tex.strip():
                    continue
                if first:
                    out.append("\\item %s\n" % tex)
                else:
                    out.append("\\par %s\\par\n" % tex)
                first = False
            else:  # raw
                raw = piece[1]
                if not raw.strip():
                    continue
                if first:
                    out.append("\\item " + raw)
                    if not raw.endswith("\n"):
                        out.append("\n")
                else:
                    out.append(raw if raw.endswith("\n") else raw + "\n")
                first = False
        if first:
            out.append("\\item\n")
        return "".join(out)

    def _render_mono_item(self, li, *, zh: bool) -> str:
        slots, blocks = self._split_slots(li)
        pieces = []
        for i in range(len(blocks) + 1):
            tex = self._render_inline_parts(slots[i], zh)
            if tex:
                pieces.append(("mono", tex, zh))
            if i < len(blocks):
                b = blocks[i]
                if self._is_equation_block(b):
                    pieces.append(("raw", self._equation_latex(b)))
                elif b.tag in ("ul", "ol"):
                    pieces.append(("raw", self.list_block(b, zh=zh)))
                elif b.tag == "p":
                    tex2 = self._render_inline_element(b, zh)
                    if tex2:
                        pieces.append(("mono", tex2, zh))
                else:
                    pieces.append(("raw", self.block(b, zh=zh)))
        return self._render_item_pieces(pieces)

    def list_block(self, el, *, zh: bool) -> str:
        env = "itemize" if el.tag == "ul" else "enumerate"
        out = ["\\begin{%s}\n" % env]
        ks = kids(el)
        i = 0
        while i < len(ks):
            li = ks[i]
            if li.tag != "li":
                i += 1
                continue
            if is_orig(li) and i + 1 < len(ks) and is_trans(ks[i + 1]):
                tli = ks[i + 1]
                out.append(self._render_item_pieces(self._pair_sides(li, tli)))
                i += 2
                continue
            if is_trans(li) and i > 0 and is_orig(ks[i - 1]):
                i += 1
                continue
            # plain <li> whose direct children are bilingual-original/translation pairs
            child_ks = kids(li)
            if any(is_orig(c) for c in child_ks):
                pieces = []
                j = 0
                while j < len(child_ks):
                    c = child_ks[j]
                    if is_orig(c) and j + 1 < len(child_ks) and is_trans(child_ks[j + 1]):
                        pieces.extend(self._pair_sides(c, child_ks[j + 1]))
                        j += 2
                        continue
                    if self._is_equation_block(c):
                        pieces.append(("raw", self._equation_latex(c)))
                    elif c.tag in ("ul", "ol"):
                        pieces.append(("raw", self.list_block(c, zh=zh)))
                    j += 1
                out.append(self._render_item_pieces(pieces))
                i += 1
                continue
            out.append(self._render_mono_item(li, zh=zh))
            i += 1
        out.append("\\end{%s}\n" % env)
        return "".join(out)


# ---------------------------------------------------------------------------
# Document model
# ---------------------------------------------------------------------------


class Doc:
    def __init__(self, path: Path):
        self.path = path
        self.tree = etree.parse(str(path), etree.XMLParser(recover=True, huge_tree=True))
        # drop XHTML namespaces so tag comparisons stay simple
        for el in self.tree.iter():
            if isinstance(el.tag, str) and el.tag.startswith("{"):
                el.tag = etree.QName(el).localname
        self.body = self.tree.getroot().find(".//body")
        if self.body is None:
            self.body = self.tree.getroot().find(".//body")
        self.container = self.body
        ks = kids(self.body)
        if ks and ks[0].tag in ("div", "nav", "section") and not (is_orig(ks[0]) or is_trans(ks[0])):
            self.container = ks[0]
            while True:
                ks = kids(self.container)
                if len(ks) == 1 and ks[0].tag in ("div", "nav", "section") and not (
                    is_orig(ks[0]) or is_trans(ks[0])
                ):
                    self.container = ks[0]
                    continue
                break
        self.units = self.build_units()

    def build_units(self):
        ks = kids(self.container)
        units = []
        i = 0
        while i < len(ks):
            e = ks[i]
            if is_orig(e) and i + 1 < len(ks) and is_trans(ks[i + 1]):
                units.append(("pair", e, ks[i + 1]))
                i += 2
                continue
            units.append(("node", e, None))
            i += 1
        return units


def whole_block_chapter(doc: Doc) -> bool:
    pairs = [u for u in doc.units if u[0] == "pair"]
    if len(pairs) != 1:
        return False
    return len(kids(unwrap(pairs[0][1]))) > 2


def chapter_meta(doc: Doc, ctx: Ctx | None = None):
    """Return (num, en_title, zh_title) and drop those units."""
    num = en = zh = ""
    rest = []
    render = (lambda el: ws_clean(ctx.inline(el))) if ctx is not None else (lambda el: clean_heading(raw_text(el)))
    for u in doc.units:
        h = heading_of(u[1]) if u[0] == "pair" else None
        if h is not None and "chapterNumber" in cls(h) and not num:
            num = clean_heading(raw_text(h))
            continue
        if h is not None and "chapterTitle" in cls(h) and not en:
            en = render(h)
            zh = render(heading_of(u[2]))
            continue
        rest.append(u)
    return (num, en, zh), rest


def section_level(units) -> str | None:
    levels = set()
    for u in units:
        if u[0] != "pair":
            continue
        h = heading_of(u[1])
        if h is None:
            continue
        c = cls(h)
        if "chapterNumber" in c or "chapterTitle" in c or "mainHeading" in c:
            continue
        for lv in ("heading-1", "heading-2", "heading-3"):
            if lv in c:
                levels.add(lv)
    for lv in ("heading-1", "heading-2", "heading-3"):
        if lv in levels:
            return lv
    return None


def split_sections(units, level, render=None):
    """Split unit list at section heading pairs. Returns [(num,en,zh,[units]), ...]."""
    if level is None:
        return [("", "", "", units)]
    out = []
    cur = ("", "", "", [])
    for u in units:
        if u[0] == "pair":
            h = heading_of(u[1])
            if h is not None and level in cls(h):
                zh_h = heading_of(u[2])
                if render is not None:
                    en_t = esc(clean_heading(raw_text(h)))
                    zh_t = esc(clean_heading(raw_text(zh_h))) if zh_h is not None else en_t
                else:
                    en_t = clean_heading(raw_text(h))
                    zh_t = clean_heading(raw_text(zh_h)) if zh_h is not None else en_t
                n, en_t2 = strip_num(en_t)
                _, zh_t2 = strip_num(zh_t)
                if cur[3]:
                    out.append(cur)
                cur = (n, en_t2, zh_t2, [])
                continue
        cur[3].append(u)
    if cur[3]:
        out.append(cur)
    return out


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------


CAPNUM = re.compile(r"(表|图)\s*\d+\.\d+")


def trim_caption(text: str) -> str:
    """Drop a leaked sentence fragment glued in front of a caption number."""
    m = CAPNUM.search(text or "")
    if m and m.start() > 0:
        return text[m.start():]
    return text


def is_swallowed(cell) -> bool:
    """A table cell whose Chinese side is a whole paragraph that leaked into it."""
    zh = re.sub(r"\\[a-zA-Z]+\{?", "", cell.get("zh") or "")
    en = re.sub(r"\\[a-zA-Z]+\{?", "", cell.get("en") or "")
    return len(zh) > 90 and len(zh) > 3 * max(1, len(en))


class Renderer:
    def __init__(self, ctx: Ctx):
        self.ctx = ctx

    # heading pair -> macro
    def heading(self, orig, trans, level) -> str:
        h = heading_of(orig)
        c = cls(h)
        en = esc(clean_heading(raw_text(h)))
        zhh = heading_of(trans)
        zh = esc(clean_heading(raw_text(zhh))) if zhh is not None else en
        en_n, en_t = strip_num(en)
        zh_n, zh_t = strip_num(zh)
        num = zh_n or en_n
        if "mainHeading" in c:
            return "\\bimatter{%s}{%s}\n" % (zh, en)
        if "heading-1" in c:
            return "\\bisec{%s}{%s}{%s}\n" % (num, en_t, zh_t)
        return "\\bisub{%s}{%s}{%s}\n" % (num, en_t, zh_t)

    def flow(self, units, level, skip_headings=False) -> str:
        """Render a list of units (pairs / bare nodes), attaching table/figure captions."""
        out = []
        i = 0
        pending_cap = None
        while i < len(units):
            u = units[i]
            if u[0] == "node":
                el = u[1]
                if el is not None and el.tag in ("table", "figure"):
                    cap = pending_cap
                    pending_cap = None
                    nxt = units[i + 1] if i + 1 < len(units) else None
                    if cap is None and nxt is not None and nxt[0] == "pair" and is_figref(nxt[1]):
                        cap = (self.ctx.inline(nxt[2]), self.ctx.inline(nxt[1]))
                        i += 1
                    out.append(self.table_or_figure(el, cap))
                    i += 1
                    continue
                out.append(self.node_block(el))
                i += 1
                continue
            orig, trans = u[1], u[2]
            if is_figref(orig):
                nxt = units[i + 1] if i + 1 < len(units) else None
                if nxt is not None and nxt[0] == "node" and nxt[1] is not None and nxt[1].tag in ("table", "figure"):
                    pending_cap = (self.ctx.inline(trans), self.ctx.inline(orig))
                i += 1
                continue
            h = heading_of(orig)
            if h is not None and skip_headings:
                i += 1
                continue
            if h is not None:
                if "chapterNumber" in cls(h):
                    i += 1
                    continue
                out.append(self.heading(orig, trans, level))
                i += 1
                continue
            o = unwrap(orig)
            if o.tag in ("table", "figure"):
                cap = pending_cap
                pending_cap = None
                out.append(self.table_or_figure(o, cap))
                i += 1
                continue
            out.append(self.pair(orig, trans, units, i))
            i += 1
        return "".join(out)

    def table_or_figure(self, el, cap=None) -> str:
        if el.tag == "table":
            return self.table(el, cap)
        img = el.find(".//img")
        if img is None:
            return ""
        name = os.path.basename(img.get("src") or "")
        alt = (img.get("alt") or "").strip()
        zh = cap[0] if cap else ""
        en = cap[1] if cap else esc(alt)
        if zh or en:
            return "\\bifig{%s}{%s}{%s}\n" % (name, zh, en)
        return "\\bifigraw{%s}\n" % name

    def pair(self, orig, trans, units, idx) -> str:
        o = unwrap(orig)
        t = unwrap(trans)
        pre = o if o.tag == "pre" else (t if t.tag == "pre" else None)
        if pre is None:
            pre = o.find(".//pre")
        if pre is None:
            pre = t.find(".//pre")
        if pre is not None:
            return self.code("".join(pre.itertext()))
        for side in (o, t):
            if set(cls(side)) & {"note", "packt_tip", "note-one", "packt_tip-one"}:
                return self.box_single(side) if side is not t else self.box_single(side)
        if t.tag in ("p", "div", "ul", "ol") or o.tag in ("p", "div", "ul", "ol"):
            zh = self.ctx.block(t, zh=True)
            en = self.ctx.block(o, zh=False)
            if norm(raw_text(t)) == norm(raw_text(o)) and norm(raw_text(o)):
                # identical in both languages (URLs, numbers, code snippets): keep once
                if zh.strip():
                    return zh
            return zh + en
        return ""

    def node_block(self, el) -> str:
        if el is None:
            return ""
        tag = el.tag
        if tag == "figure":
            img = el.find(".//img")
            if img is None:
                return ""
            alt = (img.get("alt") or "").strip()
            name = os.path.basename(img.get("src") or "")
            if alt:
                return "\\bifig{%s}{}{%s}\n" % (name, esc(alt))
            return "\\bifigraw{%s}\n" % name
        if tag == "pre":
            return self.code("".join(el.itertext()))
        if tag == "table":
            return self.table(el)
        if tag == "ul" or tag == "ol":
            return self.simple_list(el)
        if tag == "p":
            body = self.ctx.inline(el)
            if not body.strip():
                return ""
            return "\\begin{zhblock}%s\\end{zhblock}\n" % body
        if tag == "div":
            c_ = cls(el)
            if "note" in c_ or "packt_tip" in c_ or "note-one" in c_ or "packt_tip-one" in c_:
                return self.box_single(el)
            out = "".join(self.node_block(c) for c in kids(el))
            if not out.strip() and (raw_text(el) or "").strip():
                # a div whose payload is bare text (no <p>): the old code dropped it,
                # which is how 39 callouts lost their bodies
                return self.ctx.block(el, zh=not is_orig(el))
            return out
        if tag in HEAD_TAGS:
            text = clean_heading(raw_text(el))
            n, t2 = strip_num(text)
            if "mainHeading" in cls(el):
                return "\\bimatter{%s}{}\n" % text
            if el.tag == "h1":
                return "\\bisec{%s}{}{%s}\n" % (n, t2)
            if el.tag == "h2":
                return "\\bisub{%s}{}{%s}\n" % (n, t2)
            return ""
        if tag in ("section", "nav"):
            return "".join(self.node_block(c) for c in kids(el))
        return ""

    def simple_list(self, el) -> str:
        return self.ctx.list_block(el, zh=True)

    def code(self, text: str) -> str:
        return "\\begin{codebox}\n\\begin{lstlisting}\n%s\n\\end{lstlisting}\n\\end{codebox}\n" % text.rstrip("\n")

    def box(self, orig, trans, units, idx) -> str:
        o, t = unwrap(orig), unwrap(trans)
        env = "tipbox" if ("tip" in " ".join(cls(o) + cls(t))) else "notebox"
        return self.emit_box(env, o, t)

    def emit_box(self, env, o, t) -> str:
        # title: first <strong class=screenText> in either side, else pseudo title
        def take_title(el):
            for s in el.iter():
                if isinstance(s.tag, str) and s.tag == "strong" and "screenText" in cls(s):
                    return s
            return None

        title_en = title_zh = ""
        body_o, body_t = o, t
        s_o, s_t = take_title(o), take_title(t)
        if s_o is not None:
            title_en = clean_heading(raw_text(s_o))
        if s_t is not None:
            title_zh = clean_heading(raw_text(s_t))
        zh = self.ctx.block(t, zh=True)
        en = self.ctx.block(o, zh=False)
        # drop the title paragraph from the body (it is rendered in the title bar)
        if title_zh:
            zh = re.sub(r"\\begin\{zhblock\}%s\\end\{zhblock\}\n?" % re.escape(self.ctx.inline(s_t)), "", zh, count=1)
        if title_en:
            en = re.sub(r"\\begin\{enblock\}%s\\end\{enblock\}\n?" % re.escape(self.ctx.inline(s_o)), "", en, count=1)
        return "\\begin{%s}{%s}{%s}\n%s%s\\end{%s}\n" % (env, title_zh, title_en, zh, en, env)

    def box_single(self, el) -> str:
        c_ = cls(el)
        env = "tipbox" if "tip" in c_ else "notebox"
        ks = kids(el)
        units = []
        i = 0
        while i < len(ks):
            if is_orig(ks[i]) and i + 1 < len(ks) and is_trans(ks[i + 1]):
                units.append(("pair", ks[i], ks[i + 1]))
                i += 2
            else:
                units.append(("node", ks[i], None))
                i += 1
        title_zh = title_en = ""
        s_zh = None
        # the box title is the first pair carrying a <strong class="screenText">
        for u in units:
            if u[0] != "pair":
                continue
            s_en = next((x for x in u[1].iter() if isinstance(x.tag, str) and x.tag == "strong"
                         and "screenText" in cls(x)), None)
            if s_en is None:
                continue
            s_zh = next((x for x in u[2].iter() if isinstance(x.tag, str) and x.tag == "strong"
                         and "screenText" in cls(x)), None)
            title_en = self.ctx.inline(s_en)
            title_zh = self.ctx.inline(s_zh) if s_zh is not None else ""
            self._title_en_el, self._title_zh_el = s_en, s_zh
            break
        body = self.flow(units, None)
        # strip the run-in title from the body: it is printed in the title bar.
        # Never drop the whole paragraph — it usually IS the box body.
        for env_name, title in (("zhblock", title_zh), ("enblock", title_en)):
            if not title:
                continue
            # the title run may reach the body bare or wrapped in an emphasis macro
            for t in (title, "\\screenkw{%s}" % title, "\\kw{%s}" % title, "\\textbf{%s}" % title):
                head = "\\begin{%s}%s" % (env_name, t)
                at = body.find(head)
                if at < 0:
                    continue
                body = body[:at] + "\\begin{%s}" % env_name + body[at + len(head):]
                body = re.sub(r"^(\\begin\{%s\})[\\s:：\uff1a]*" % env_name, r"\1", body, count=1)
                break
        return "\\begin{%s}{%s}{%s}\n%s\\end{%s}\n" % (env, title_zh, title_en, body, env)

    # -- tables ---------------------------------------------------------
    def table(self, tbl, cap=None) -> str:
        rows = tbl.findall(".//tr")
        if not rows:
            return ""
        grid = []
        header = []
        spill = []

        def repair_shift(row):
            """Interleaver sometimes shifts the translation one cell to the right."""
            if not row or not is_swallowed(row[0]):
                return row
            spill.append(row[0]["zh"])
            out_row = []
            for i, c in enumerate(row):
                nxt = row[i + 1] if i + 1 < len(row) else None
                zh = nxt["zh"] if nxt else c["en"]
                out_row.append({"zh": zh, "en": c["en"]})
            return out_row
        for tr in rows:
            cells = [c for c in kids(tr) if c.tag in ("th", "td")]
            is_head = any(c.tag == "th" for c in cells)
            row = []
            for c in cells:
                row.append(self.cell_pair(c))
            if is_head and not grid:
                header = row
            else:
                grid.append(row)
        if not header:
            header = grid.pop(0) if grid else []
        header = repair_shift(header)
        grid = [repair_shift(r) for r in grid]
        ncol = max([len(header)] + [len(r) for r in grid]) if (header or grid) else 0
        if ncol == 0:
            return ""
        # column spec
        # weights from content length so wide columns get more room
        def plain(t):
            return re.sub(r"\\[a-zA-Z]+(\{[^{}]*\})?", "", t)
        avg = []
        for j in range(ncol):
            texts = [plain(c["zh"]) + plain(c["en"]) for r in grid for c in ([r[j]] if j < len(r) else [])]
            avg.append(max(6.0, min(70.0, (sum(len(t) for t in texts) / max(1, len(texts))))))
        tot = sum(avg) or 1
        weights = [ncol * a / tot for a in avg]
        spec_cols = []
        for w in weights:
            if abs(w - 1.0) < 0.08:
                spec_cols.append(">{\\RaggedRight\\arraybackslash}X")
            else:
                spec_cols.append(">{{\\hsize=%.3f\\hsize\\RaggedRight\\arraybackslash}}X" % w)
        if ncol > 12:
            spec = "".join("c" for _ in range(ncol))
            font = "\\fontsize{6.4}{7.6}\\selectfont"
            wrap = True
        else:
            spec = "@{}" + "".join(spec_cols) + "@{}"
            font = "\\footnotesize" if ncol >= 6 else "\\small"
            wrap = False
        out = ["\\par\\vspace{0.7em}\n"]
        out.append("{\\centering%s\\color{black}\n" % font)
        out.append("\\begin{xltabular}{\\linewidth}{%s}\n" % spec)
        caprow = ""
        if cap and (cap[0] or cap[1]):
            # the caption lives inside a macro: a bare \par or \end{...} in the
            # table body aborts tabularx's body scan (\TX@get@body)
            caprow = ("\\multicolumn{%d}{@{}l@{}}{\\bitabcaption{%s}{%s}}"
                      "\\\\ \\addlinespace[2pt]\n" % (ncol, trim_caption(cap[0]), cap[1]))
        out.append("\\toprule\n")
        # header
        hdr = []
        for c in header:
            if is_swallowed(c):
                spill.append(c["zh"])
                c = dict(c, zh=c["en"])
            if c["en"] and c["en"] != c["zh"]:
                hdr.append(r"\thcell{%s}{%s}" % (c["zh"], c["en"]))
            else:
                hdr.append(r"\thcell{%s}{}" % c["zh"])
        out.append(caprow)
        out.append(" & ".join(hdr) + r" \\" + "\n\\midrule\n\\endfirsthead\n")
        out.append(r"\toprule" + "\n" + (caprow if caprow else "") + " & ".join(hdr) + r" \\" + "\n\\midrule\n\\endhead\n")
        out.append("\\bottomrule\n\\endlastfoot\n")
        for r in grid:
            cells = []
            for j in range(ncol):
                c = r[j] if j < len(r) else None
                if c is None:
                    cells.append("")
                    continue
                if is_swallowed(c):
                    spill.append(c["zh"])
                    c = dict(c, zh=c["en"])
                if c["en"] and c["en"] != c["zh"] and norm(c["en"]) != norm(c["zh"]):
                    cells.append(r"\tdcell{%s}{%s}" % (c["zh"], c["en"]))
                else:
                    cells.append(c["zh"])
            out.append(" & ".join(cells).rstrip(" & ") + r" \\" + "\n")
        out.append("\\end{xltabular}\\par}\n\\vspace{0.7em}\n")
        for frag in spill:
            frag = (frag.replace(r"\textbf{", "{").replace(r"\kw{", "{")
                        .replace(r"\screenkw{", "{").replace(r"\emph{", "{"))
            out.append("\\begin{zhblock}%s\\end{zhblock}\n" % frag)
        return "".join(out)

    def cell_pair(self, cell) -> dict:
        ks = kids(cell)
        zh = en = ""
        if len(ks) >= 2 and is_orig(ks[0]) and is_trans(ks[1]):
            self.ctx.lang = "en"
            en = self.cell_inline(unwrap(ks[0]))
            self.ctx.lang = "zh"
            zh = self.cell_inline(unwrap(ks[1]))
        elif len(ks) == 1 and is_orig(ks[0]):
            en = self.cell_inline(unwrap(ks[0]))
            zh = en
        else:
            self.ctx.lang = "zh"
            zh = self.cell_inline(cell)
            en = zh
        return {"zh": zh, "en": en}

    def cell_inline(self, el) -> str:
        """Inline render for table cells: no paragraph environments, no duplication."""
        if el is None:
            return ""
        if el.tag in HEAD_TAGS or el.tag == "p":
            return self.plain_cell(self.ctx.inline(el).strip())
        if el.tag in ("ul", "ol"):
            return "; ".join(self.ctx.inline(li).strip() for li in kids(el) if li.tag == "li")
        if el.tag == "div":
            parts = []
            own = (el.text or "").strip()
            child_txt = "".join(raw_text(c) for c in kids(el)).strip()
            if own and norm(own) != norm(child_txt):
                parts.append(esc(own))
            for c in kids(el):
                parts.append(self.cell_inline(c))
            return r"\newline ".join([p for p in (x.strip() for x in parts) if p])
        return self.plain_cell(self.ctx.inline(el).strip())

    @staticmethod
    def plain_cell(text: str) -> str:
        """Table cells are already styled by thcell/tdcell: drop inline colours."""
        return text.replace(r"\kw{", r"\textbf{").replace(r"\screenkw{", r"\textbf{")

# ---------------------------------------------------------------------------
# Whole-block chapters (original and translation each one large div)
# ---------------------------------------------------------------------------


def split_whole_side(el):
    """Split one large bilingual block into [(heading_el_or_None, [nodes])] on section <h1>."""
    out = []
    cur_head = None
    cur = []
    for c in kids(el):
        if c.tag in HEAD_TAGS and "heading-1" in cls(c):
            if cur_head is not None or cur:
                out.append((cur_head, cur))
            cur_head = c
            cur = []
        else:
            cur.append(c)
    out.append((cur_head, cur))
    return out


def whole_chapter_meta(orig_el, trans_el, ctx: Ctx | None = None):
    """Chapter number/title live inside the single big block."""
    num = en = zh = ""
    render = (lambda el: ws_clean(ctx.inline(el))) if ctx is not None else (lambda el: clean_heading(raw_text(el)))
    for el in orig_el.iter():
        if not isinstance(el.tag, str) or el.tag not in HEAD_TAGS:
            continue
        if "chapterNumber" in cls(el) and not num:
            num = clean_heading(raw_text(el))
        if "chapterTitle" in cls(el) and not en:
            en = render(el)
    for el in trans_el.iter():
        if isinstance(el.tag, str) and el.tag in HEAD_TAGS and "chapterTitle" in cls(el):
            zh = render(el)
            break
    return num, en, zh or en


def render_whole(renderer: Renderer, orig_el, trans_el, log):
    # remove chapter opener headings from both sides
    for el in (orig_el, trans_el):
        for h in list(el.iter()):
            if isinstance(h.tag, str) and h.tag in HEAD_TAGS and (
                "chapterNumber" in cls(h) or "chapterTitle" in cls(h)
            ):
                parent = h.getparent()
                if parent is not None:
                    parent.remove(h)
                    if parent.tag in ("div", "p") and not kids(parent) and not raw_text(parent):
                        gp = parent.getparent()
                        if gp is not None:
                            gp.remove(parent)
    o_parts = split_whole_side(orig_el)
    t_parts = split_whole_side(trans_el)
    out = []
    if len(o_parts) != len(t_parts):
        log.append(f"  ! whole-block section count mismatch: {len(o_parts)} vs {len(t_parts)}")
    n = min(len(o_parts), len(t_parts))
    for i in range(n):
        h_o, nodes_o = o_parts[i]
        h_t, nodes_t = t_parts[i]
        head = ""
        if h_o is not None:
            en = esc(clean_heading(raw_text(h_o)))
            zh = esc(clean_heading(raw_text(h_t))) if h_t is not None else en
            nn, en2 = strip_num(en)
            _, zh2 = strip_num(zh)
            head = "\\bisec{%s}{%s}{%s}\n" % (nn, en2, zh2)
        ps_o = [x for x in nodes_o if x.tag in ("p", "pre", "table", "figure", "ul", "ol", "div")]
        ps_t = [x for x in nodes_t if x.tag in ("p", "pre", "table", "figure", "ul", "ol", "div")]
        body = [head]
        if len(ps_o) == len(ps_t):
            for a, b in zip(ps_o, ps_t):
                body.append(pair_direct(renderer, a, b))
        else:
            log.append(f"  ! section {i}: paragraph count {len(ps_o)} vs {len(ps_t)} — sequential layout")
            zh_txt = "".join(renderer.node_block(x) for x in ps_t)
            en_txt = "".join(renderer.node_block(x) for x in ps_o)
            body.append(zh_txt + "\\begin{enblock}{\\color{engray}\\small 以下为英文原文}\\end{enblock}\n" + en_txt)
        out.append("".join(body))
    return out


def pair_direct(renderer: Renderer, a, b):
    if a.tag == "pre" or b.tag == "pre":
        pre = a if a.tag == "pre" else b
        return renderer.code("".join(pre.itertext()))
    if a.tag == "table" or b.tag == "table":
        return renderer.table(a if a.tag == "table" else b)
    if a.tag == "figure" or b.tag == "figure":
        return renderer.node_block(a if a.tag == "figure" else b)
    zh = renderer.ctx.block(b, zh=True)
    en = renderer.ctx.block(a, zh=False)
    return zh + en


# ---------------------------------------------------------------------------
# Book generation
# ---------------------------------------------------------------------------


def prepare_tex_dirs():
    TEX.mkdir(parents=True, exist_ok=True)
    for d in TEX.glob("ch*"):
        if d.is_dir():
            shutil.rmtree(d)
    for f in TEX.glob("ch*.tex"):
        f.unlink()
    for f in list(TEX.glob("front*.tex")) + list(TEX.glob("back*.tex")):
        f.unlink()


def gen_book():
    sizes = prepare_images()
    prepare_tex_dirs()
    ctx = Ctx(sizes)
    r = Renderer(ctx)
    log = []
    chapters = []
    for i in range(1, 28):
        path = SRC / "OEBPS" / "Text" / f"Chapter_{i}.xhtml"
        doc = Doc(path)
        (num, en, zh), rest = chapter_meta(doc, ctx)
        cdir = TEX / f"ch{i:02d}"
        cdir.mkdir(exist_ok=True)
        lines = []
        if not num:
            num = str(i)
            en = en or f"Chapter {i}"
            zh = zh or en
        lines.append("\\bichap{%s}{%s}{%s}\n" % (num, en, zh))
        if whole_block_chapter(doc):
            o_el, t_el = unwrap(doc.units[0][1]), unwrap(doc.units[0][2])
            wnum, wen, wzh = whole_chapter_meta(o_el, t_el, ctx)
            num, en, zh = wnum or num, wen or en, wzh or zh
            lines[-1] = "\\bichap{%s}{%s}{%s}\n" % (num, en, zh)
            sec_bodies = render_whole(r, o_el, t_el, log)
            for j, body in enumerate(sec_bodies):
                (cdir / f"sec{j:02d}.tex").write_text(body)
                lines.append("\\input{ch%02d/sec%02d}\n" % (i, j))
            nsect = len(sec_bodies)
        else:
            level = section_level(rest)
            secs = split_sections(rest, level, render=lambda el: ctx.inline(el))
            for j, (sn, sen, szh, units) in enumerate(secs):
                body = []
                if sen or szh:
                    body.append("\\bisec{%s}{%s}{%s}\n" % (sn, sen, szh))
                body.append(r.flow(units, level))
                (cdir / f"sec{j:02d}.tex").write_text("".join(body))
                lines.append("\\input{ch%02d/sec%02d}\n" % (i, j))
            nsect = len(secs)
        (TEX / f"ch{i:02d}.tex").write_text("".join(lines))
        chapters.append((i, num, zh, en, nsect))

    # front / back matter
    front = []
    cover = SRC / "OEBPS" / "Text" / "cover.xhtml"
    front.append(("cover", cover))
    front.append(("front_matter", SRC / "OEBPS" / "Text" / "Front_Matter.xhtml"))
    front.append(("preface", SRC / "OEBPS" / "Text" / "Preface.xhtml"))
    for name, path in front:
        doc = Doc(path)
        (TEX / f"front_{name}.tex").write_text(r.flow(doc.units, None))
    back = []
    back.append(("other_books", SRC / "OEBPS" / "Text" / "Other_Books_You_May_Enjoy.xhtml"))
    back.append(("attribution", SRC / "OEBPS" / "tbl-attribution.xhtml"))
    for name, path in back:
        doc = Doc(path)
        (TEX / f"back_{name}.tex").write_text(r.flow(doc.units, None))
    # index (special)
    (TEX / "back_index.tex").write_text(render_index(ctx))

    # book.tex
    (TEX / "front_title.tex").write_text(title_page())
    b = ["\\input{preamble}\n", "\\begin{document}\n", "\\frontmatter\n"]
    b.append(cover_page())
    b.append("\\input{front_title}\n")
    b.append("\\thispagestyle{empty}\\input{front_front_matter}\n\\input{front_preface}\n")
    b.append("\\tableofcontents\n\\clearpage\n\\mainmatter\n")
    for i in range(1, 28):
        b.append("\\input{ch%02d}\n" % i)
    b.append("\\backmatter\n\\input{back_other_books}\n\\input{back_attribution}\n\\input{back_index}\n")
    b.append("\\end{document}\n")
    (TEX / "book.tex").write_text("".join(b))

    # preamble copy with resolved paths
    pre = (TEX / "preamble.tex").read_text()
    pre = pre.replace("FONTDIR/", "../fonts/")
    # Latin Modern directory is machine specific: resolve it once here
    import subprocess as _sp
    try:
        lm = _sp.run(["kpsewhich", "lmroman10-regular.otf"], capture_output=True, text=True).stdout.strip()
        pre = pre.replace("LMDIR/", str(Path(lm).parent) + "/")
    except Exception:
        pass
    (TEX / "preamble_resolved.tex").write_text(pre)
    (TEX / "book.tex").write_text((TEX / "book.tex").read_text().replace("\\input{preamble}", "\\input{preamble_resolved}"))

    for row in chapters:
        log.append("ch%02d  %-3s %-28s sections=%d" % (row[0], row[1], row[2][:28], row[4]))
    (ROOT / "out" / "gen.log").write_text("\n".join(log))
    print("\n".join(log))
    print("total sections:", sum(c[4] for c in chapters))


def title_page() -> str:
    return r"""
\title{机器学习交易实战\\[0.9em]\large Machine Learning for Trading\\[1.5em]\normalsize 第三版 · Third Edition}
\author{Stefan Jansen}
\date{中英双语 · LaTeX 重排版}
\maketitle
\clearpage
"""


def cover_page() -> str:
    """Original Packt cover, full page, no decorations."""
    cover = IMG / "cover.jpg"
    if not cover.exists():
        cover = IMG / "9781803243191.jpg"
    return (
        "\\thispagestyle{empty}\n"
        "\\newgeometry{margin=0pt}\n"
        "\\noindent\\includegraphics[width=\\paperwidth,height=\\paperheight,keepaspectratio]{%s}\n"
        "\\restoregeometry\n\\clearpage\n" % str(cover)
    )


def render_index(ctx: Ctx) -> str:
    doc = Doc(SRC / "OEBPS" / "Text" / "Index.xhtml")
    out = ["\\bimatter{索引}{Index}\n", "\\begin{multicols}{2}\\small\n"]
    seen = set()
    for u in doc.units:
        if u[0] != "pair":
            continue
        o, t = unwrap(u[1]), unwrap(u[2])
        c = cls(t)
        if "index-section-head" in c:
            out.append("\\indexhead{%s}\n" % ctx.inline(t))
            continue
        if "mainHeading" in c:
            continue
        text = ctx.inline(t).strip()
        text = re.sub(r"\\dotfill.*$", "", text)
        if not text or text in seen:
            continue
        seen.add(text)
        lev = "index-level-2" in c or t.find(".//*[@class='index-level-2']") is not None
        out.append("{\\footnotesize %s%s\\par}\n" % ("\\quad" if lev else "", text))
    out.append("\\end{multicols}\n")
    return "".join(out)


# ---------------------------------------------------------------------------
# Stats
# ---------------------------------------------------------------------------


def stats():
    sizes = json.loads((ROOT / "images" / "sizes.json").read_text()) if (ROOT / "images" / "sizes.json").exists() else prepare_images()
    ctx = Ctx(sizes)
    total = 0
    for i in range(1, 28):
        doc = Doc(SRC / "OEBPS" / "Text" / f"Chapter_{i}.xhtml")
        (num, en, zh), rest = chapter_meta(doc, ctx)
        wb = whole_block_chapter(doc)
        level = section_level(rest)
        secs = ["whole-block"] if wb else split_sections(rest, level)
        total += len(secs)
        ext = ", ".join(sorted({x for u in rest if u[0] == "node" for x in [u[1].tag]}))
        # element census for this chapter
        found = []
        for u in rest:
            el = u[1]
            if el.tag in ("table",):
                found.append("table")
            if el.tag == "figure":
                found.append("figure")
            if el.tag == "pre":
                found.append("pre")
            if el.tag == "div" and (set(cls(el)) & {"note", "packt_tip"}):
                found.append("box")
        print(f"ch{i:02d} level={level} sections={len(secs)} bare_nodes={ext or '-'} inline={','.join(sorted(set(found)))}")
    print("TOTAL", total)


# ---------------------------------------------------------------------------
# Sample document
# ---------------------------------------------------------------------------


def gen_sample():
    """Build a ~10 page style specimen from real book content."""
    sizes = prepare_images()
    ctx = Ctx(sizes)
    r = Renderer(ctx)
    picks = {}
    used_tables = set()
    chap_pick = None

    def want(key):
        return key not in picks

    def cap_for(units, k):
        nxt = units[k + 1] if k + 1 < len(units) else None
        if nxt is not None and nxt[0] == "pair" and is_figref(nxt[1]):
            return (ctx.inline(nxt[2]), ctx.inline(nxt[1]))
        prv = units[k - 1] if k > 0 else None
        if prv is not None and prv[0] == "pair" and is_figref(prv[1]):
            return (ctx.inline(prv[2]), ctx.inline(prv[1]))
        return None

    for i in range(1, 28):
        doc = Doc(SRC / "OEBPS" / "Text" / f"Chapter_{i}.xhtml")
        (num, en, zh), rest = chapter_meta(doc, ctx)
        if whole_block_chapter(doc):
            continue
        level = section_level(rest)
        secs = split_sections(rest, level, render=lambda el: ctx.inline(el))
        for (sn, sen, szh, units) in secs:
            for k, u in enumerate(units):
                if u[0] == "node":
                    el = u[1]
                    if el is None:
                        continue
                    c_ = set(cls(el))
                    if want("note") and (c_ & {"note", "note-one"}):
                        picks["note"] = r.box_single(el)
                    if want("tip") and (c_ & {"packt_tip", "packt_tip-one"}):
                        picks["tip"] = r.box_single(el)
                    if want("pre") and el.tag == "pre":
                        picks["pre"] = r.code("".join(el.itertext()))
                    if want("figure") and el.tag == "figure":
                        picks["figure"] = r.table_or_figure(el, cap_for(units, k))
                    if want("ul") and el.tag == "ul" and len(kids(el)) >= 4:
                        picks["ul"] = r.ctx.block(el, zh=True)
                    if want("ol") and el.tag == "ol":
                        picks["ol"] = r.ctx.block(el, zh=True)
                    if el.tag == "table" and id(el) not in used_tables:
                        if want("table_num"):
                            cols = len([c for c in kids(el.findall(".//tr")[0]) if c.tag in ("th", "td")])
                            if cols <= 5:
                                picks["table_num"] = (None, r.table(el, cap_for(units, k)))
                                used_tables.add(id(el))
                        if want("table_txt") and len(raw_text(el)) > 900 and id(el) not in used_tables:
                            picks["table_txt"] = r.table(el)
                            used_tables.add(id(el))
                    continue
                o, t = unwrap(u[1]), unwrap(u[2])
                txt = raw_text(t)
                if want("para") and len(txt) > 160 and o.tag == "p" and not is_figref(u[1]):
                    picks["para"] = r.pair(u[1], u[2], units, k)
                if want("math") and o.tag == "p" and "inlimg" in r.pair(u[1], u[2], units, k):
                    picks["math"] = r.pair(u[1], u[2], units, k)
                if want("note") and (set(cls(o)) & {"note", "note-one"}):
                    picks["note"] = r.box_single(o)
                if want("tip") and (set(cls(o)) & {"packt_tip", "packt_tip-one"}):
                    picks["tip"] = r.box_single(o)
                if want("pre"):
                    pre = o if o.tag == "pre" else o.find(".//pre")
                    if pre is None:
                        pre = t.find(".//pre")
                    if pre is not None:
                        picks["pre"] = r.code("".join(pre.itertext()))
                if want("figure") and o.tag == "figure":
                    picks["figure"] = r.table_or_figure(o, cap_for(units, k))
                if want("ul") and o.tag == "ul" and len(kids(o)) >= 4:
                    picks["ul"] = r.ctx.block(o, zh=True)
                if want("ol") and o.tag == "ol":
                    picks["ol"] = r.ctx.block(o, zh=True)
                if o.tag == "table" and id(o) not in used_tables:
                    if want("table_num"):
                        cols = len([c for c in kids(o.findall(".//tr")[0]) if c.tag in ("th", "td")])
                        if cols <= 5:
                            picks["table_num"] = (None, r.table(o, cap_for(units, k)))
                            used_tables.add(id(o))
                    if want("table_txt") and len(raw_text(o)) > 900 and id(o) not in used_tables:
                        picks["table_txt"] = r.table(o)
                        used_tables.add(id(o))

    def lbl(zh, en=""):
        return ("\\par\\vspace{1.1em}{\\sffamily\\bfseries\\small\\color{accent2}【%s】}"
                "{\\footnotesize\\color{engray}\\hspace{0.5em}%s}\\par\\vspace{0.35em}\n" % (zh, en))

    parts = ["\\input{preamble_resolved}\n\\begin{document}\n\\frontmatter\n",
             cover_page(),
             "\\thispagestyle{empty}\n\\vspace*{2.2cm}\n",
             "{\\centering\\Huge\\bfseries 排版样式样张\\par}\n",
             "\\vspace{0.8em}\n",
             "{\\centering\\large\\color{engray} Bilingual typesetting specimen\\par}\n",
             "\\vspace{0.5em}\n",
             "{\\centering\\normalsize\\color{engray} 全书所有元素，取自真实内容\\par}\n",
             "\\vspace{1.6em}\n",
             "{\\centering\\begin{minipage}{0.78\\linewidth}\\centering\\small ",
             
             "中文正文：苹方 SC（无衬线）；英文原文：小一号、灰色。公式与行内公式：Computer Modern 衬线数学字体（LaTeX 默认）。",
             "表格数据只保留一份，表头与描述性文字中英并存。\\par\\end{minipage}\\par}\n",
             "\\clearpage\n",
             "\\tableofcontents\n\\clearpage\n\\mainmatter\n"]

    # one real chapter opening + two real sections, to show the reading flow
    d3 = Doc(SRC / "OEBPS" / "Text" / "Chapter_3.xhtml")
    (n3, e3, z3), _ = chapter_meta(d3, ctx)
    parts.append("\\bichap{%s}{%s}{%s}\n" % (n3, e3, z3))
    for f in ("ch03/sec00", "ch03/sec01", "ch03/sec04", "ch03/sec05"):
        if (TEX / (f + ".tex")).exists():
            parts.append("\\input{%s}\n" % f)

    parts.append("\\bimatter{样式清单}{Style sheet}\n")
    order = [("para", "中英对照段落", "bilingual paragraph"),
             ("math", "行内公式（位图，按原图尺寸）", "inline math"),
             ("ul", "无序列表", "bullet list"),
             ("ol", "有序列表", "numbered list"),
             ("table_num", "数值型表格：数据只保留一份，表头双语", "numeric table"),
             ("table_txt", "描述型表格：描述文字中英并存", "descriptive table"),
             ("note", "注意框", "note box"),
             ("tip", "技巧框", "tip box"),
             ("pre", "代码块", "code block"),
             ("figure", "插图与双语图注", "figure + bilingual caption")]
    for key, zh, en in order:
        v = picks.get(key)
        if v is None:
            continue
        parts.append("\\needspace{9\\baselineskip}\n\\bisub{}{%s}{%s}\n" % (en, zh))
        if key == "table_num":
            cap, tbl = v
            if cap:
                parts.append("\\tabcaption{%s}{%s}\n" % (cap[0], cap[1]))
            parts.append(tbl)
        else:
            parts.append(v)

    parts.append("\\end{document}\n")
    (TEX / "sample.tex").write_text("".join(parts))
    missing = [k for k, _, _ in order if k not in picks]
    print("specimen built; missing:", missing)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "gen"
    ensure_extracted()
    if cmd == "gen":
        gen_book()
    elif cmd == "stats":
        stats()
    elif cmd == "sample":
        gen_sample()
    elif cmd == "images":
        prepare_images()
        print("images ready")
    else:
        print(__doc__)
