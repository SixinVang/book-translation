#!/usr/bin/env python3
"""DocBook (Lustre manual) bilingual EPUB -> LaTeX draft generator.

Mechanical 80 % only: tag mapping, escaping, image sizing, chapter splitting.
Every emitted section file is a draft that a worker rewrites with judgement.

Usage:
  python src/docbook2tex.py gen      # tex/units/*.tex + tex/book.tex
  python src/docbook2tex.py sample   # sample/sample.tex (style specimen)
  python src/docbook2tex.py stats
"""

from __future__ import annotations

import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

from lxml import etree

# Path-only adaptation: BOOK_ROOT (per-book work dir) and BOOK_EPUB come from env.
import os as _os
ROOT = Path(_os.environ.get("BOOK_ROOT", str(Path(__file__).resolve().parent.parent)))
EPUB = Path(_os.environ.get("BOOK_EPUB", str(ROOT / "src" / "book.zh-bilingual.restored.epub")))
BUILD = ROOT / "build" / "epub"
TEX = ROOT / "tex"
UNITS = TEX / "units"
IMG = ROOT / "images"
SAMPLE = ROOT / "sample"

NS = {"x": "http://www.w3.org/1999/xhtml"}
SKIP_FILES = {"bk01-toc.html", "tbl-attribution.xhtml", "ix01.html"}

TEXT_ESCAPES = {
    "\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$",
    "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}


def esc(text: str) -> str:
    out = []
    for ch in text:
        out.append(TEXT_ESCAPES.get(ch, ch))
    return "".join(out)


def code_arg(raw: str) -> str:
    """Escape a \\code{} argument and add breakpoints inside long tokens."""
    out = esc(raw)
    out = out.replace(r"\_", "\\_\\allowbreak{}")
    out = re.sub(r"([\-.:/])", r"\1\\allowbreak{}", out)
    out = re.sub(r"([a-z])([A-Z])", r"\1\\allowbreak{}\2", out)
    return out


def esc_code(text: str) -> str:
    """Escape for \\code{}: keep spaces, escape specials."""
    return esc(text).replace(" ", "~") if text.strip() else ""


def cls(el) -> list[str]:
    return (el.get("class") or "").split()


def local(el) -> str:
    return etree.QName(el).localname


def norm(text: str) -> str:
    text = text.replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def text_of(el) -> str:
    return norm("".join(el.itertext()))


# ---------------------------------------------------------------------------
# EPUB access
# ---------------------------------------------------------------------------


def extract() -> Path:
    stamp = BUILD / ".done"
    # Re-extract when the EPUB is newer than the cached tree: a stale build/
    # silently keeps emitting the previous translation into tex/units/.
    if stamp.exists() and stamp.stat().st_mtime >= EPUB.stat().st_mtime:
        return BUILD
    if BUILD.exists():
        shutil.rmtree(BUILD)
    BUILD.mkdir(parents=True)
    with zipfile.ZipFile(EPUB) as z:
        z.extractall(BUILD)
    stamp.write_text("ok")
    return BUILD


def spine() -> list[str]:
    opf = (BUILD / "OEBPS" / "content.opf").read_text(encoding="utf-8")
    ids = {}
    for m in re.finditer(r"<item\b([^>]*)/>", opf):
        a = m.group(1)
        i = re.search(r'id="([^"]+)"', a)
        h = re.search(r'href="([^"]+)"', a)
        if i and h:
            ids[i.group(1)] = h.group(1).replace("./", "")
    return [ids[s] for s in re.findall(r'<itemref[^>]*idref="([^"]+)"', opf) if s in ids]


def load(name: str):
    path = BUILD / "OEBPS" / name
    parser = etree.XMLParser(recover=True, huge_tree=True)
    return etree.parse(str(path), parser).getroot()


# ---------------------------------------------------------------------------
# Inline rendering
# ---------------------------------------------------------------------------


def inline(el, lang: str = "zh") -> str:
    """Render an inline subtree to LaTeX."""
    out = [esc(el.text or "")]
    for child in el:
        tag, c = local(child), cls(child)
        inner = inline(child, lang)
        if tag in ("a",):  # xref / link: keep the (translated) text
            out.append(inner)
        elif tag == "code" or "literal" in c:
            out.append(r"\code{%s}" % code_arg(text_of(child)))
        elif tag == "em" and "replaceable" in c:
            out.append(r"\ph{%s}" % code_arg(text_of(child)))
        elif tag in ("em", "i") or "emphasis" in c or "italic" in c:
            out.append(inner if inner.startswith(r"\emph{") else r"\emph{%s}" % inner)
        elif tag in ("strong", "b") or "bold" in c or "strong" in c:
            out.append(inner if inner.startswith(r"\textbf{") else r"\textbf{%s}" % inner)
        elif tag == "sup":
            out.append(r"\textsuperscript{%s}" % inner)
        elif tag == "sub":
            out.append(r"\textsubscript{%s}" % inner)
        elif tag == "br":
            out.append(r"\\")
        elif tag == "img":
            out.append(r"\bifigraw{%s}" % image_path(child))
        elif tag in ("span", "abbr", "acronym"):
            out.append(inner)
        else:
            out.append(inner)
        out.append(esc(child.tail or ""))
    return "".join(out)


URL_RE = re.compile(r"(https?://[^\s{}$<>\u3000-\u9fff\uff00-\uffef]+)")


def linkify(text: str) -> str:
    """Wrap bare URLs in \\url{} so xurl can break them inside a column."""
    return URL_RE.sub(lambda m: r"\url{%s}" % m.group(1), text)


def render_inlines(el, lang="zh") -> str:
    """Paragraph-level renderer: keeps inline markup, collapses whitespace."""
    raw = inline(el, lang)
    return linkify(raw.strip())


# ---------------------------------------------------------------------------
# Images
# ---------------------------------------------------------------------------


def image_path(el) -> str:
    src = el.get("src") or ""
    name = Path(src).name
    return name


def prepare_images() -> dict:
    IMG.mkdir(parents=True, exist_ok=True)
    figdir = BUILD / "OEBPS" / "figures"
    sizes = {}
    if figdir.exists():
        for f in figdir.iterdir():
            if f.is_file():
                shutil.copy2(f, IMG / f.name)
                sizes[f.name] = f.stat().st_size
    return sizes


# ---------------------------------------------------------------------------
# Block rendering
# ---------------------------------------------------------------------------


def payload(wrapper):
    """The single block element inside a bilingual wrapper (or the wrapper)."""
    if wrapper is None:
        return None
    kids = [k for k in wrapper if isinstance(k.tag, str)]
    if len(kids) == 1:
        return kids[0]
    return wrapper


def child_pairs(container):
    """Group the bilingual wrappers of a container into (zh, en) pairs.

    DocBook+translator markup alternates div.bilingual-original /
    div.bilingual-translation. A plain block (table, figure, section) is
    returned as (None, el).
    """
    out = []
    kids = list(container)
    i = 0
    while i < len(kids):
        k = kids[i]
        c = cls(k)
        if "bilingual-original" in c:
            if i + 1 < len(kids) and "bilingual-translation" in cls(kids[i + 1]):
                out.append((payload(kids[i + 1]), payload(k)))
                i += 2
            else:
                out.append((None, payload(k)))
                i += 1
        elif "bilingual-translation" in c:
            out.append((payload(k), None))
            i += 1
        elif local(k) in ("a",) and not (k.tail or "").strip():
            i += 1  # id anchors
        else:
            out.append((None, k))
            i += 1
    return out


def para_pair(zh, en) -> list[str]:
    """A paragraph pair: Chinese body, English source in grey below."""
    zhtext = render_inlines(zh) if zh is not None else ""
    entext = render_inlines(en) if en is not None else ""
    if not zhtext and not entext:
        return []
    if not entext:
        return [r"\begin{zhblock}%s\end{zhblock}" % zhtext, ""]
    if not zhtext:
        return [r"\begin{enblock}%s\end{enblock}" % entext, ""]
    return [r"\bi{%s}{%s}" % (zhtext, entext), ""]


def heading_pair(container, depth=0):
    """(zh, en) heading elements inside a titlepage, descending plain wrappers."""
    if container is None or depth > 6:
        return None, None
    items = child_pairs(container)
    for z, e in items:
        node = e if e is not None else z
        if node is not None and local(node) in ("h1", "h2", "h3", "h4"):
            return z, e
    for z, e in items:
        node = e if e is not None else z
        if node is not None and local(node) == "div":
            rz, re_ = heading_pair(node, depth + 1)
            if rz is not None or re_ is not None:
                return rz, re_
    return None, None


def heading_text_pair(container):
    z, e = heading_pair(container)
    if e is None and z is None:
        return "", ""
    en = text_of(e) if e is not None else text_of(z)
    zh = text_of(z) if z is not None else en
    if not zh.strip():
        zh = en
    return norm_heading(strip_heading_fragment(zh, en)), norm_heading(en)


def heading_level(el) -> int:
    for child in el.iter():
        if local(child) in ("h1", "h2", "h3"):
            return int(local(child)[1])
    return 1


def heading_depth(text: str) -> int:
    """1 for `12.` / 2 for `12.3.` / 3 for `12.3.4.`, 0 when unnumbered."""
    m = re.match(r"^\s*(\d+(?:\.\d+)*)\.?\s", text)
    if not m:
        return 0
    return min(3, m.group(1).count(".") + 1)


def render_heading(zh, en, level: int) -> list[str]:
    zht = text_of(zh) if zh is not None else ""
    ent = text_of(en) if en is not None else ""
    if not zht.strip():
        zht = ent
    zht = strip_heading_fragment(zht, ent)
    level = max(level, heading_depth(zht))
    zht = norm_heading(zht)
    ent = norm_heading(ent)
    macro = {1: "bisecF", 2: "bisubF", 3: "bisubsubF"}.get(level, "bisubsubF")
    return [r"\%s{%s}{%s}" % (macro, esc(zht), esc(ent)), ""]


NUM_PREFIX = re.compile(r"^\s*([0-9IVX]+\.(?:[0-9]+\.)*)\s*")


def strip_heading_fragment(zh: str, en: str) -> str:
    """Drop the tail of a sentence that the engine glued in front of a heading.

    Eleven headings come out as `\u67e5\u770b\u547d\u540d\u7a7a\u95f4\u7684 LFSCK \u72b6\u600136.4.3.2.1. \u63cf\u8ff0`: the numbering of the English
    heading is present, but a fragment of the preceding sentence precedes it.
    If the Chinese title carries the English number but does not start with it,
    everything before the number is that fragment.
    """
    if not zh:
        return zh
    m = NUM_PREFIX.match(en or "")
    if m and not re.match("^\\s*(第|[0-9IVX])", zh):
        idx = zh.find(m.group(1))
        if idx > 0:
            zh = zh[idx:].lstrip()
    return _cut_at_full_stop(zh)


def _cut_at_full_stop(zh: str) -> str:
    """A heading never contains a sentence-final full stop in the middle.

    When one appears, everything up to and including it is the tail of the
    previous sentence that the engine glued in front of the real title
    (`12.2.1. 中，也能在未使用作业调度器的环境中工作。 Jobstats 工作原理`).
    The title keeps its numbering.
    """
    m = NUM_PREFIX.match(zh)
    prefix, rest = (zh[: m.end()], zh[m.end():]) if m else ("", zh)
    i = rest.rfind("。")
    if i < 0 or i >= len(rest) - 1:
        return zh
    tail = rest[i + 1:].strip(" )）．.，,、；:")
    if len(tail) >= 2:
        rest = tail
    else:
        rest = rest[:i]
    return (prefix + rest).strip()


ROMAN = {"一": "I", "二": "II", "三": "III", "四": "IV", "五": "V", "六": "VI"}


def norm_heading(text: str) -> str:
    text = norm(text)
    # artefacts of the engine's sentence realignment inside a box
    text = re.sub(r"^[\s　]*中拆分而来[。.]?", "", text)
    text = re.sub(r"^第\s*([0-9]+)\s*章\s*[.。、,]?\s*", r"第 \1 章 ", text)
    text = re.sub(r"^第\s*([IVX]+)\s*部分[。：:，,]?\s*", r"第 \1 部分 ", text)
    text = re.sub(r"^第\s*([一二三四五六七八九十]+)\s*部分[。：:，,]?\s*",
                  lambda m: "第 %s 部分 " % ROMAN.get(m.group(1), m.group(1)), text)
    text = re.sub(r"^第\s*([IVX]+)\s*部分\s+", r"第 \1 部分 ", text)
    # a heading is not a sentence
    text = re.sub(r"[。．]+\s*$", "", text)
    return norm(text)


def render_list(el, zh, en, ordered: bool) -> list[str]:
    """itemizedlist / orderedlist: pair items, keep paragraphs, code and
    nested lists inside an item as separate blocks."""
    env = "enumerate" if ordered else "itemize"
    base = en if en is not None else zh

    def find_list(root, allow=("ul", "ol")):
        if local(root) in allow:
            return root
        for sub in root.iter():
            if local(sub) in allow:
                return sub
        return root

    ul = find_list(base)
    zl = find_list(zh if zh is not None else base)
    items = [c for c in ul if local(c) == "li"]
    zitems = [c for c in zl if local(c) == "li"]
    lines = [r"\begin{%s}" % env]
    for idx, item in enumerate(items):
        zit = zitems[idx] if idx < len(zitems) else None
        pairs_ = child_pairs(item)
        zpairs = child_pairs(zit) if zit is not None else []
        first = True
        for j, (iz, ie) in enumerate(pairs_):
            node = ie if ie is not None else iz
            zn = zpairs[j][0] if j < len(zpairs) else None
            tag = local(node)
            if tag == "p":
                ztext = render_inlines(zn) if zn is not None else ""
                etext = render_inlines(node)
                macro = "bili" if first else "bicont"
                if ztext and etext and ztext != etext:
                    lines.append(r"\%s{%s}{%s}" % (macro, ztext, etext))
                else:
                    prefix = r"\item " if first else ""
                    body = ztext or etext
                    lines.append(prefix + r"\begin{enblock}%s\end{enblock}" % body)
                first = False
            elif tag == "pre":
                if first:
                    lines.append(r"\item")
                    first = False
                lines += render_code(zn, node)
            elif tag in ("ul", "ol"):
                lines += render_list(node, zn, node, ordered=(tag == "ol"))
            elif tag == "div":
                if first:
                    lines.append(r"\item")
                    first = False
                lines += dispatch(node, zn, node)
            else:
                text = render_inlines(node)
                prefix = r"\item " if first else ""
                if text:
                    lines.append(prefix + r"\begin{enblock}%s\end{enblock}" % text)
                first = False
    lines.append(r"\end{%s}" % env)
    lines.append("")
    return lines


def render_varlist(el, zh, en) -> list[str]:
    base = en if en is not None else zh
    lines = [r"\begin{description}[style=nextline,leftmargin=0pt]"]
    for entry in base:
        if local(entry) != "varlistentry":
            continue
        term = entry.find("x:term", NS)
        if term is None:
            term = entry.find("term")
        desc = [c for c in entry if local(c) == "listitem"]
        t = text_of(term) if term is not None else ""
        d = render_inlines(desc[0]) if desc else ""
        lines.append(r"\item[{\bfseries %s}] %s" % (esc(t), d))
    lines.append(r"\end{description}")
    lines.append("")
    return lines


def render_code(zh, en) -> list[str]:
    """A <pre> block: one copy only (translation == source), verbatim."""
    el = en if en is not None else zh
    body = text_of_pre(el)
    if not body.strip():
        return []
    return [
        r"\begin{codebox}",
        r"\begin{lstlisting}",
        body,
        r"\end{lstlisting}",
        r"\end{codebox}",
        "",
    ]


def text_of_pre(el) -> str:
    """Preserve the line structure of a <pre> block."""
    parts = []

    def walk(node):
        if node.text:
            parts.append(node.text)
        for child in node:
            walk(child)
            if child.tail:
                parts.append(child.tail)

    walk(el)
    text = "".join(parts)
    text = text.replace("\xa0", " ")
    text = re.sub(r"\n{3,}", "\n\n", text)
    return normalise_pre(text.strip("\n"))


def normalise_pre(text: str) -> str:
    """Tidy shell-config blocks whose source lines are padded and broken.

    The DocBook source of the ip2nets examples carries column padding and
    mid-word breaks ("#even cl\\" / "ients;\\"). A block where most lines end
    with a backslash is a continuation block: collapse the padding and indent
    the continuation lines, which is what the reader expects. Blocks that look
    like program output keep their spacing untouched.
    """
    lines = text.split("\n")
    if len(lines) < 2:
        return text
    cont = sum(1 for line in lines if line.rstrip().endswith("\\"))
    if cont < 2 or cont < len(lines) - 1:
        return text
    out = []
    for i, line in enumerate(lines):
        stripped = re.sub(r"[ \t]{2,}", " ", line.strip())
        if i == 0:
            out.append(stripped)
        else:
            out.append("    " + stripped)
    return "\n".join(out)


def render_box(el, zh, en, kind: str) -> list[str]:
    """note / caution / warning / tip / important box."""
    base = en if en is not None else zh
    title_zh, title_en = "", ""
    body_nodes = []
    for z, e in child_pairs(base):
        node = e if e is not None else z
        if local(node) in ("h1", "h2", "h3", "h4") or "title" in cls(node):
            title_en = text_of(node)
            title_zh = text_of(z) if z is not None else title_en
        else:
            body_nodes.append((z, e))
    macro = {"note": "notebox", "important": "notebox", "tip": "tipbox",
             "caution": "cautionbox", "warning": "warnbox"}.get(kind, "notebox")
    lines = [r"\begin{%s}{%s}{%s}" % (macro, esc(title_zh or kind.title()), esc(title_en))]
    for z, e in body_nodes:
        node = e if e is not None else z
        tag, c = local(node), cls(node)
        if tag == "p":
            lines += para_pair(z, e)
        elif tag == "pre":
            lines += render_code(z, e)
        elif tag == "div":
            if "itemizedlist" in c or local(node) == "ul":
                lines += render_list(node, z, e, ordered=False)
            elif "orderedlist" in c:
                lines += render_list(node, z, e, ordered=True)
            elif "simplelist" in c:
                lines += para_pair(z, e)
            else:
                lines += render_blocks_plain(node)
        elif tag in ("ul", "ol"):
            lines += render_list(node, z, e, ordered=(tag == "ol"))
        else:
            lines += para_pair(z, e)
    lines.append(r"\end{%s}" % macro)
    lines.append("")
    return lines


def render_blocks_plain(el) -> list[str]:
    out = []
    for z, e in child_pairs(el):
        node = e if e is not None else z
        out += dispatch(node, z, e, plain=True)
    return out


def render_versionbox(el) -> list[str]:
    """Intel 'Introduced in Lustre 2.x' box: label + embedded content."""
    lines = [r"\begin{versionbox}"]
    for z, e in child_pairs(el):
        node = e if e is not None else z
        if "versionlabel" in cls(node):
            zt = text_of(z) if z is not None else text_of(node)
            lines.append(r"\versionlabel{%s}" % esc(zt))
        elif "versioncontent" in cls(node):
            zkids = [k for k in (z if z is not None else node) if isinstance(k.tag, str)]
            ekids = [k for k in node if isinstance(k.tag, str)]
            for j, ek in enumerate(ekids):
                zk = zkids[j] if j < len(zkids) else None
                lines += dispatch(ek, zk, ek)
        else:
            lines += dispatch(node, z, e)
    lines.append(r"\end{versionbox}")
    lines.append("")
    return lines


def render_figure(el) -> list[str]:
    zh_cap, en_cap, img = "", "", None
    for z, e in child_pairs(el):
        node = e if e is not None else z
        if local(node) == "p" and "title" in cls(node):
            en_cap = text_of(node)
            zh_cap = text_of(z) if z is not None else en_cap
        elif local(node) == "img":
            img = node
        elif "figure-contents" in cls(node) or "mediaobject" in cls(node):
            for sub in node.iter():
                if local(sub) == "img":
                    img = sub
                    break
    if img is None:
        return []
    path = image_path(img)
    if not zh_cap and not en_cap:
        return [r"\bifigraw{%s}" % path, ""]
    return [r"\bifig{%s}{%s}{%s}" % (path, esc(zh_cap), esc(en_cap)), ""]


def has_descendant(el, names, classes=()) -> bool:
    for sub in el.iter():
        if sub is el:
            continue
        if local(sub) in names:
            return True
        c = cls(sub)
        if any(n in c for n in classes):
            return True
    return False


def li_pair(li) -> tuple[str, str]:
    """One list item inside a table cell, as a (zh, en) pair.

    A cell often holds a bullet list where every <li> carries its own
    original+translation pair; rendering the <li> as a whole would concatenate
    the two languages into one paragraph."""
    zh = en = ""
    for child in li:
        c = cls(child)
        if "bilingual-translation" in c:
            zh = render_inlines(child)
        elif "bilingual-original" in c:
            en = render_inlines(child)
    if not zh and not en:
        en = render_inlines(li)
    return zh, en


def cell_chunks(cell):
    """Flatten a <td>/<th> into ('en'|'zh'|'par'|'pre'|'list', value) chunks.

    DocBook tables keep the English text as bare text nodes of the cell and put
    the translation in a following div.bilingual-translation, so walking child
    elements with child_pairs() alone silently drops the English half (and, for
    revision-history style tables, the whole row).
    """
    if (cell.text or "").strip():
        yield "en", esc(cell.text)
    for child in cell:
        c = cls(child)
        ln = local(child)
        if "bilingual-translation" in c:
            yield "zh", render_inlines(child)
        elif "bilingual-original" in c:
            yield "en", render_inlines(child)
        elif ln == "br":
            yield "par", ""
        elif ln == "pre":
            yield "pre", esc(text_of_pre(child))
        elif ln in ("ul", "ol"):
            yield "list", [li_pair(li) for li in child if local(li) == "li"]
        elif ln == "table":
            continue
        elif ("bilingual-original" in c or "bilingual-translation" in c):
            yield ("zh" if "bilingual-translation" in c else "en"), render_inlines(child)
        elif has_descendant(
            child,
            ("ul", "ol"),
            ("bilingual-original", "bilingual-translation", "itemizedlist", "orderedlist"),
        ):
            # A wrapper <div class="para">/<div class="itemizedlist"> around the real
            # bilingual content: rendering the wrapper as a whole would concatenate
            # the two languages into one paragraph.
            yield from cell_chunks(child)
        else:
            yield "en", render_inlines(child)
        if (child.tail or "").strip():
            yield "en", esc(child.tail)


def cell_text(cell) -> tuple[str, str, str, list]:
    """A table cell may hold several paragraphs, a list or a <pre>.

    Returns (zh, en, raw, items): zh/en are the two languages joined with \\par;
    raw is set when the cell must be emitted as a pre-rendered body; items is the
    list of (zh, en) pairs when the cell's content is a bullet list, so the caller
    can give every item its own table row (a single row taller than the page
    cannot be broken by longtable and gets clipped)."""
    out = {"en": [], "zh": []}
    raw_parts: list[str] = []
    items_all: list = []
    buf: list[str] = []
    lang = "en"

    def flush() -> None:
        nonlocal buf
        text = "".join(buf).strip()
        if text:
            out[lang].append(text)
        buf = []

    for kind, value in cell_chunks(cell):
        if kind == "par":
            flush()
        elif kind == "pre":
            flush()
            buf.append(r"{\ttfamily\footnotesize " + value + "}")
            flush()
        elif kind == "list":
            flush()
            items = []
            for zh_i, en_i in value:
                if not zh_i and not en_i:
                    continue
                items.append((zh_i, en_i))
                if not zh_i or zh_i == en_i:
                    raw_parts.append(en_i or zh_i)
                elif not en_i:
                    raw_parts.append(zh_i)
                else:
                    raw_parts.append(r"\tdcell{%s}{%s}" % (zh_i, en_i))
            items_all.extend(items)
        elif kind == "zh":
            flush()
            lang = "zh"
            buf.append(value)
        else:
            if lang == "zh":
                flush()
                lang = "en"
            buf.append(value)
    flush()
    zh = r" \par ".join(out["zh"])
    en = r" \par ".join(out["en"])
    raw = r" \par ".join(raw_parts)
    return strip_bold(zh), strip_bold(en), raw, (items_all or None)


def cell_span(td):
    return cell_text(td)


def strip_bold(text: str) -> str:
    while text.startswith(r"\textbf{") and text.endswith("}"):
        depth = 0
        for i, ch in enumerate(text):
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    if i == len(text) - 1:
                        text = text[len(r"\textbf{"):-1]
                        break
                    return text
    return text


def table_rows(table) -> list[tuple[bool, list[dict]]]:
    """Rows of one <table> in document order, with colspan/rowspan recorded.

    Only direct children of the table are walked so that a nested table inside a
    cell cannot inject its own rows. A row outside thead/tbody/tfoot (very
    common in this DocBook source) is a body row, not a silently dropped one.
    """

    def cells_of(tr):
        cells = []
        for td in tr:
            if local(td) not in ("th", "td"):
                continue
            zhc, enc, raw, items = cell_span(td)
            cells.append(
                {
                    "zh": zhc,
                    "en": enc,
                    "raw": raw,
                    "items": items,
                    "cs": max(1, int(td.get("colspan") or 1)),
                    "head": local(td) == "th",
                }
            )
        return cells

    rows: list[tuple[bool, list[dict]]] = []
    for child in table:
        ln = local(child)
        if ln in ("thead", "tbody", "tfoot"):
            for tr in child:
                if local(tr) == "tr":
                    rows.append((ln == "thead", cells_of(tr)))
        elif ln == "tr":
            rows.append((False, cells_of(child)))
    return rows


def expanded_widths(rows: list[tuple[bool, list[dict]]]) -> tuple[int, list[float]]:
    """Column count and per-column weights, honouring colspan."""
    ncols = max([sum(c["cs"] for c in cells) for _, cells in rows] or [0])
    if ncols <= 0:
        return 0, []
    expanded = []
    for _, cells in rows:
        flat = [(c["zh"], c["en"]) for c in cells for _ in range(c["cs"])]
        expanded.append(flat[:ncols])
    return ncols, column_weights(expanded, ncols)


def emit_row(cells: list[dict], ncols: int, weights: list[float], head: bool) -> str:
    """One table row; spanned cells become \\multicolumn over summed weights."""
    cells = list(cells)
    filled = sum(c["cs"] for c in cells)
    if filled < ncols:
        cells += [{"zh": "", "en": "", "raw": "", "items": None, "cs": 1, "head": head}
                  for _ in range(ncols - filled)]
    out = []
    idx = 0
    for c in cells:
        if c.get("raw"):
            # A cell whose body is already rendered (a bilingual list inside a cell).
            body = c["raw"]
        else:
            body = r"\thcell{%s}{%s}" % (c["zh"], c["en"]) if (c["head"] or head) else (
                r"\tdcell{%s}{%s}" % (c["zh"], c["en"])
                if c["zh"] and c["zh"] != c["en"]
                else (c["zh"] or c["en"])
            )
        if c["cs"] > 1:
            width = sum(weights[idx:idx + c["cs"]])
            body = r"\multicolumn{%d}{>{\hsize=%.2f\hsize\RaggedRight\arraybackslash}X}{%s}" % (
                min(c["cs"], ncols - idx), width, body)
        out.append(body)
        idx += c["cs"]
    return " & ".join(out) + r" \\"


def expand_list_rows(rows: list[tuple[bool, list[dict]]]) -> list[tuple[bool, list[dict]]]:
    """Give every item of a bilingual list-in-cell its own table row.

    longtable cannot break a row, so a cell holding twenty bullet items made a
    single row taller than the text block and the overflow was silently clipped
    (an almost blank page, then the rest of the items gone). One row per item
    fixes pagination; the sibling label cells (a rowspan group title) appear on
    the first row only, which is how the source renders too.
    """
    out: list[tuple[bool, list[dict]]] = []
    for head, cells in rows:
        count = 1
        for c in cells:
            if c.get("items"):
                count = max(count, len(c["items"]))
        if count == 1:
            out.append((head, cells))
            continue
        for i in range(count):
            split = []
            for c in cells:
                cc = dict(c)
                items = c.get("items")
                if items:
                    zh_i, en_i = items[i] if i < len(items) else ("", "")
                    cc["zh"], cc["en"], cc["raw"] = zh_i, en_i, ""
                elif i > 0:
                    cc["zh"], cc["en"], cc["raw"] = "", "", ""
                split.append(cc)
            out.append((head, split))
    return out


def render_table(el, zh, en, caption_zh="", caption_en="") -> list[str]:
    table = None
    for sub in el.iter():
        if local(sub) == "table":
            table = sub
            break
    if table is None:
        return []
    rows = expand_list_rows(table_rows(table))
    ncols, weights = expanded_widths(rows)
    if ncols == 0 or not rows:
        return []
    head_rows = [cells for is_head, cells in rows if is_head]
    body_rows = [cells for is_head, cells in rows if not is_head]
    spec = "".join(r">{\hsize=%.2f\hsize\RaggedRight\arraybackslash}X" % w for w in weights)
    cap = (r"\multicolumn{%d}{@{}l@{}}{\bitabcaption{%s}{%s}}\\ \addlinespace[2pt]"
           % (ncols, caption_zh, caption_en)) if (caption_zh or caption_en) else ""
    header = [emit_row(cells, ncols, weights, True) for cells in head_rows[:1]]

    lines = [r"{\centering\small\color{black}",
             r"\begin{xltabular}{\linewidth}{%s}" % spec]
    if cap:
        lines.append(cap)
    lines.append(r"\toprule")
    lines.extend(header)
    lines.append(r"\endfirsthead")
    if cap:
        lines.append(cap)
    lines.append(r"\toprule")
    lines.extend(header)
    lines.append(r"\endhead")
    lines.append(r"\bottomrule")
    lines.append(r"\endlastfoot")
    for cells in body_rows:
        lines.append(emit_row(cells, ncols, weights, False))
        lines.append(r"\addlinespace[1pt]")
    lines.append(r"\end{xltabular}")
    lines.append(r"}")
    lines.append("")
    return lines


def column_weights(rows, ncols) -> list[float]:
    """Weight columns by the mean visible length, floored so no column
    collapses to a two-character sliver."""
    lengths = [0.0] * ncols
    counts = [0] * ncols
    for row in rows:
        for i, (zh, en) in enumerate(row[:ncols]):
            text = re.sub(r"\\[a-zA-Z]+", "", en or zh or "")
            lengths[i] += len(text)
            counts[i] += 1
    means = [(lengths[i] / counts[i]) if counts[i] else 6.0 for i in range(ncols)]
    means = [max(10.0, min(v, 160.0)) for v in means]
    floor = 0.55
    # A narrow column makes \code{} and short headers overlap the next cell;
    # every column gets at least 0.55 of the average width before normalising.
    while True:
        total = sum(means)
        weights = [ncols * v / total for v in means]
        low = [i for i, w in enumerate(weights) if w < floor]
        if not low:
            return [round(w, 2) for w in weights]
        for i in low:
            means[i] *= 1.6


def render_glossentry(el) -> list[str]:
    term_zh = term_en = ""
    body = []
    for z, e in child_pairs(el):
        node = e if e is not None else z
        if "glossterm" in cls(node) or local(node) in ("dt",):
            term_en = text_of(node)
            term_zh = text_of(z) if z is not None else term_en
        elif "glossdef" in cls(node):
            body.append((z, e))
        elif local(node) in ("dd", "p"):
            body.append((z, e))
    lines = [r"\glossentry{%s}{%s}" % (esc(term_zh), esc(term_en))]
    for z, e in body:
        node = e if e is not None else z
        lines += para_pair(z, e)
    lines.append(r"\glossend")
    lines.append("")
    return lines


def dispatch(node, zh, en, plain: bool = False) -> list[str]:
    """Render one block (with its optional translation sibling)."""
    tag, c = local(node), cls(node)
    if tag == "p" and "title" in c:
        return []
    if tag == "p":
        return para_pair(zh, en)
    if tag == "pre":
        return render_code(zh, en)
    if tag == "div":
        if "section" in c:
            if zh is not None and zh is not node and local(zh) == "div" and "section" in cls(zh):
                return render_section_aligned(zh, node)
            return render_section(node)
        if "note" in c:
            return render_box(node, zh, en, "note")
        if "caution" in c:
            return render_box(node, zh, en, "caution")
        if "warning" in c:
            return render_box(node, zh, en, "warning")
        if "tip" in c:
            return render_box(node, zh, en, "tip")
        if "important" in c:
            return render_box(node, zh, en, "important")
        if "versionstamp" in c:
            zt = et = ""
            for zz, ee in child_pairs(node):
                nn = ee if ee is not None else zz
                for sub in nn.iter():
                    if "versionlabel" in cls(sub):
                        et = text_of(sub)
                        zt = text_of(zz) if zz is not None else et
            if not et:
                et = text_of(node)
                zt = et
            return [r"\versionstamp{%s}{%s}" % (esc(zt), esc(et)), ""]
        if "versionbox" in c:
            return render_versionbox(node)
        if "itemizedlist" in c:
            return render_list(node, zh, en, ordered=False)
        if "orderedlist" in c:
            return render_list(node, zh, en, ordered=True)
        if "variablelist" in c:
            return render_varlist(node, zh, en)
        if "figure" in c:
            return render_figure(node)
        if "table" in c:
            cap_zh, cap_en = "", ""
            for zz, ee in child_pairs(node):
                nn = ee if ee is not None else zz
                if local(nn) == "p" and "title" in cls(nn):
                    cap_en = render_inlines(nn)
                    cap_zh = render_inlines(zz) if zz is not None else cap_en
            return render_table(node, zh, en, cap_zh, cap_en)
        if "mediaobject" in c:
            return render_figure(node)
        if "glossentry" in c:
            return render_glossentry(node)
        if "glossdiv" in c:
            return render_glossdiv(node)
        if "indexdiv" in c:
            return render_indexdiv(node)
        if "blockquote" in c:
            return render_blocks_plain(node)
        if "informalexample" in c:
            return render_blocks_plain(node)
        if "simpara" in c or "formalpara" in c:
            return render_blocks_plain(node)
        return render_blocks_plain(node)
    if tag in ("ul", "ol"):
        return render_list(node, zh, en, ordered=(tag == "ol"))
    if tag == "table":
        return render_table(node, zh, en)
    if tag == "h1" or tag == "h2" or tag == "h3":
        return render_heading(zh, node, int(tag[1]))
    return []


def render_glossdiv(el) -> list[str]:
    lines = []
    for z, e in child_pairs(el):
        node = e if e is not None else z
        if local(node) in ("h1", "h2", "h3"):
            zt = text_of(z) if z is not None else text_of(node)
            lines.append(r"\glossletter{%s}" % esc(zt))
        elif local(node) == "dl":
            lines += render_glossarydl(node, z)
    lines.append("")
    return lines


def render_glossarydl(dl, zdl) -> list[str]:
    lines = []
    entries = [c for c in dl if local(c) == "dt"]
    zentries = [c for c in zdl if local(c) == "dt"] if zdl is not None else []
    dds = [c for c in dl if local(c) == "dd"]
    for idx, dt in enumerate(entries):
        zdt = zentries[idx] if idx < len(zentries) else None
        term_en = term_zh = ""
        for z, e in child_pairs(dt):
            node = e if e is not None else z
            if "glossterm" in cls(node):
                term_en = text_of(node)
                term_zh = text_of(z) if z is not None else term_en
        if not term_en:
            term_en = term_zh = text_of(dt)
        lines.append(r"\glossentry{%s}{%s}" % (esc(term_zh), esc(term_en)))
        if idx < len(dds):
            dd = dds[idx]
            zdd = None
            zdds = [c for c in zdl if local(c) == "dd"] if zdl is not None else []
            if idx < len(zdds):
                zdd = zdds[idx]
            for z, e in child_pairs(dd):
                node = e if e is not None else z
                zpair = None
                if zdd is not None:
                    zp = child_pairs(zdd)
                    zpair = zp[len(lines) % 1] if False else None
                lines += para_pair(z, e)
        lines.append(r"\glossend")
    return lines


def render_indexdiv(el) -> list[str]:
    lines = []
    for z, e in child_pairs(el):
        node = e if e is not None else z
        if local(node) in ("h1", "h2", "h3"):
            continue
        text = text_of(node)
        if text:
            lines.append(r"\indexitem{%s}" % esc(text))
    lines.append("")
    return lines


def render_section_aligned(zsec, esec) -> list[str]:
    """Two structurally identical section trees (the engine's single-chunk
    fallback wraps the whole body in one bilingual pair). Pair block by block."""
    lines = []

    def find_tp(root):
        for sub in root:
            if "titlepage" in cls(sub):
                return sub
        return None

    etp, ztp = find_tp(esec), find_tp(zsec)
    if etp is not None:
        level = heading_level(etp)
        zz, ee = heading_pair(etp)
        zzz, _ = heading_pair(ztp) if ztp is not None else (None, None)
        if zzz is not None:
            zz = zzz
        if zz is not None or ee is not None:
            lines += render_heading(zz, ee, level)
    zblocks = [k for k in zsec if "titlepage" not in cls(k)]
    eblocks = [k for k in esec if "titlepage" not in cls(k)]

    def key(el):
        for sub in el.iter():
            if local(sub) == "a" and sub.get("id"):
                return ("id", sub.get("id"))
        return ("tag", local(el))

    by_key = {}
    for k in zblocks:
        by_key.setdefault(key(k), []).append(k)
    used = set()
    for eb in eblocks:
        kk = key(eb)
        cand = None
        for z in by_key.get(kk, []):
            if id(z) not in used:
                cand = z
                break
        if cand is not None:
            used.add(id(cand))
        elif local(eb) in ("p", "pre"):
            # no id in the translation half: fall back to the same tag in order
            for z in zblocks:
                if id(z) not in used and local(z) == local(eb):
                    cand = z
                    used.add(id(z))
                    break
        lines += dispatch(eb, cand, eb)
    return lines


def render_section(div) -> list[str]:
    """div.section: titlepage (heading pair) + body blocks."""
    lines = []
    body = []
    for z, e in child_pairs(div):
        node = e if e is not None else z
        if "titlepage" in cls(node):
            level = heading_level(node)
            zz, ee = heading_pair(node)
            if zz is not None or ee is not None:
                lines += render_heading(zz, ee, level)
        else:
            body.append((z, e))
    for z, e in body:
        node = e if e is not None else z
        lines += dispatch(node, z, e)
    return lines


# ---------------------------------------------------------------------------
# Unit assembly
# ---------------------------------------------------------------------------


def unit_title(root) -> tuple[str, str]:
    """The h1 of the document, if any (used for book.tex and TOC)."""
    for z, e in child_pairs(root):
        node = e if e is not None else z
        if local(node) == "h1" or "title" in cls(node):
            return text_of(z) if z is not None else text_of(node), text_of(node)
        for sub in node.iter():
            if local(sub) == "h1":
                return text_of(sub), text_of(sub)
    title_el = root.find(".//x:head/x:title", NS)
    t = norm("".join(title_el.itertext())) if title_el is not None else ""
    return t, t


def render_unit(name: str, root) -> tuple[list[str], str, str]:
    body = root.find("x:body", NS)
    lines: list[str] = [f"% source: OEBPS/{name}"]
    kind = "section"
    for z, e in child_pairs(body):
        node = e if e is not None else z
        c = cls(node)
        if "chapter" in c:
            kind = "chapter"
            lines += render_chapter(node)
        elif "part" in c:
            kind = "part"
            lines += render_part(node)
        elif "preface" in c or "glossary" in c or "index" in c or "appendix" in c or "book" in c:
            kind = "matter"
            lines += render_matter(node)
        elif "section" in c:
            lines += dispatch(node, z, e)
        else:
            lines += dispatch(node, z, e)
    return lines, kind, name


def render_chapter(div) -> list[str]:
    lines = []
    body = []
    for z, e in child_pairs(div):
        node = e if e is not None else z
        if "titlepage" in cls(node):
            zh, en = heading_text_pair(node)
            lines.append(r"\bichapF{%s}{%s}" % (esc(zh), esc(en)))
        else:
            body.append((z, e))
    for z, e in body:
        node = e if e is not None else z
        lines += dispatch(node, z, e)
    return lines


def render_part(div) -> list[str]:
    lines = []
    body = []
    for z, e in child_pairs(div):
        node = e if e is not None else z
        if "titlepage" in cls(node):
            zh, en = heading_text_pair(node)
            lines.append(r"\bipartF{%s}{%s}" % (esc(zh), esc(en)))
        else:
            body.append((z, e))
    for z, e in body:
        node = e if e is not None else z
        lines += dispatch(node, z, e)
    return lines


def render_matter(div) -> list[str]:
    lines = []
    body = []
    for z, e in child_pairs(div):
        node = e if e is not None else z
        if "titlepage" in cls(node):
            zh, en = heading_text_pair(node)
            lines.append(r"\bimatterF{%s}{%s}" % (esc(zh), esc(en)))
        else:
            body.append((z, e))
    for z, e in body:
        node = e if e is not None else z
        lines += dispatch(node, z, e)
    return lines


# ---------------------------------------------------------------------------
# Preamble
# ---------------------------------------------------------------------------


EXTRA_PREAMBLE = r"""
% ---------- DocBook additions ----------
% Menlo has no CJK glyphs and an inline \code{} sometimes carries a Chinese
% fragment; rebinding the CJK monospace family keeps those glyphs in PingFang.
\setCJKmonofont{PingFangSC-Regular.ttf}[Path=FONTDIR/]
\newcommand{\ph}[1]{{\itshape #1}}
\newcommand{\glossentry}[2]{%
  \par\vspace{0.5em}\needspace{3\baselineskip}%
  \begin{zhblock}{\bfseries #1}\end{zhblock}%
  \begin{enblock}{\bfseries #2}\end{enblock}%
}
\newcommand{\glossletter}[1]{\par\vspace{1.1em}{\Large\bfseries #1}\par\vspace{0.3em}}
\newcommand{\glossend}{\par\vspace{0.9em}}
\newcommand{\indexitem}[1]{\par\vspace{0.05em}\noindent\hangindent=1em #1\par}
\newtcolorbox{versionbox}{enhanced,breakable,frame hidden,colback=white,
  borderline west={1.5pt}{0pt}{stressblue}, left=10pt,right=0pt,top=3pt,bottom=3pt,
  before skip=0.7em,after skip=0.7em,fontupper=\normalsize\color{black}}
\newcommand{\versionstamp}[2]{\par\vspace{0.55em}{\noindent{\color{stressblue}\rule[-0.15em]{1.5pt}{0.95em}}\hspace{0.5em}{\footnotesize\bfseries #1}%
  \ifx\relax#2\relax\else\hspace{0.5em}{\footnotesize\mdseries\color{engray}#2}\fi\par}\vspace{0.25em}}
\newcommand{\versionlabel}[1]{{\footnotesize\bfseries #1}\par\vspace{0.2em}}
\newtcolorbox{cautionbox}[2]{enhanced,breakable,frame hidden,colback=white,
  borderline west={1.8pt}{0pt}{black!45}, left=11pt,right=0pt,top=4pt,bottom=4pt,
  before skip=0.75em,after skip=0.75em,fontupper=\normalsize\color{black},
  title={\bfseries #1\ifx\relax#2\relax\else\hspace{0.6em}%
    {\footnotesize\mdseries\color{engray}#2}\fi},
  colbacktitle=white,coltitle=black,fonttitle=\normalsize,attach title to upper={\par}}
\newtcolorbox{warnbox}[2]{enhanced,breakable,frame hidden,colback=white,
  borderline west={2.4pt}{0pt}{black!70}, left=11pt,right=0pt,top=4pt,bottom=4pt,
  before skip=0.75em,after skip=0.75em,fontupper=\normalsize\color{black},
  title={\bfseries #1\ifx\relax#2\relax\else\hspace{0.6em}%
    {\footnotesize\mdseries\color{engray}#2}\fi},
  colbacktitle=white,coltitle=black,fonttitle=\normalsize,attach title to upper={\par}}

% Full-text heading macros: the number is already inside the source heading.
\newcommand{\bichapF}[2]{\clearpage\thispagestyle{empty}\phantomsection
  \addcontentsline{toc}{chapter}{#1}\markboth{#1}{#1}%
  \chapter*{#1}\vspace{-0.2em}{\centering\enstyle #2\par}\vspace{0.9em}}
\newcommand{\bipartF}[2]{\clearpage\thispagestyle{empty}\phantomsection
  \addcontentsline{toc}{part}{#1}%
  \pagestyle{empty}
  \vspace*{0.22\textheight}
  \begin{center}{\Huge\bfseries #1\par}\vspace{1.2em}{\large\color{engray} #2\par}\end{center}
  \clearpage\pagestyle{fancy}\gdef\currentsec{#1}}
\newcommand{\bimatterF}[2]{\clearpage\thispagestyle{empty}\phantomsection
  \addcontentsline{toc}{chapter}{#1}\chapter*{#1}\gdef\currentsec{#1}%
  \markboth{#1}{#1}\vspace{-0.2em}{\centering\enstyle #2\par}\vspace{0.8em}}
\newcommand{\bisecF}[2]{\phantomsection\thispagestyle{secfirst}\gdef\currentsec{#1}%
  \addcontentsline{toc}{section}{#1}\section*{#1}%
  \vspace{-0.35em}{\centering\enstyle #2\par}\vspace{0.35em}}
\newcommand{\bisubF}[2]{\phantomsection\thispagestyle{secfirst}\gdef\currentsec{#1}%
  \addcontentsline{toc}{subsection}{#1}\subsection*{#1}%
  \vspace{-0.30em}{\centering\enstyle #2\par}\vspace{0.30em}}
\newcommand{\bisubsubF}[2]{\phantomsection\gdef\currentsec{#1}%
  \addcontentsline{toc}{subsubsection}{#1}\subsubsection*{#1}%
  \vspace{-0.25em}{\centering\enstyle #2\par}\vspace{0.25em}}
\newcommand{\bicont}[2]{{\color{black}#1}\par\nopagebreak[3]\vspace{0.30\zhline}%
  \begingroup\enstyle\setlength{\parindent}{0pt}#2\par\endgroup\vspace{0.30\zhline}}
\renewcommand{\bili}[2]{\item {\color{black}#1}\par\nopagebreak[3]\vspace{0.30\zhline}%
  \begingroup\enstyle\setlength{\parindent}{0pt}#2\par\endgroup\vspace{0.30\zhline}}
"""


def write_preamble() -> Path:
    src = Path(__file__).resolve().parent.parent / "templates" / "preamble.tex"
    if not src.exists() and _os.environ.get("BOOK_SKILL_DIR"):
        src = Path(_os.environ["BOOK_SKILL_DIR"]) / "templates" / "preamble.tex"
    text = src.read_text(encoding="utf-8")
    lmdir = "/opt/homebrew/opt/texlive/texmf-dist/fonts/opentype/public/lm/" 
    import subprocess

    try:
        out = subprocess.run(["kpsewhich", "lmroman10-regular.otf"], capture_output=True, text=True).stdout.strip()
        if out:
            lmdir = str(Path(out).parent) + "/"
    except Exception:
        pass
    text += EXTRA_PREAMBLE
    text = text.replace("FONTDIR/", str(ROOT / "fonts") + "/").replace("LMDIR/", lmdir)
    (TEX / "preamble_resolved.tex").write_text(text, encoding="utf-8")
    return TEX / "preamble_resolved.tex"


def make_book(units: list[tuple[str, str, str, str]]) -> None:
    """units: (stem, kind, zh_title, en_title)"""
    lines = [
        r"\input{preamble_resolved}",
        r"\graphicspath{{../images/}}",
        r"\begin{document}",
        r"\frontmatter",
        r"\pagestyle{empty}",
        r"\input{frontmatter}",
        r"\pagestyle{fancy}",
        r"\tableofcontents",
        r"\clearpage",
        r"\mainmatter",
    ]
    for stem, kind, zh, en in units:
        lines.append(r"\input{units/%s}" % stem)
    lines.append(r"\end{document}")
    (TEX / "book.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


FRONTMATTER = r"""\thispagestyle{empty}
\vspace*{0.18\textheight}
\begin{center}
{\Huge\bfseries Lustre 软件发行版 2.x\par}
\vspace{1.0em}
{\Large\color{engray} Lustre* Software Release 2.x\par}
\vspace{2.4em}
{\large Operations Manual\par}
\vspace{3.2em}
{\normalsize 中英双语 · LaTeX 重排版\par}
\vspace{0.6em}
{\normalsize 构建日期 / Built \isoToday\par}
\vspace{2.0em}
{\footnotesize\color{engray}
Copyright \copyright{} 2010, 2011 Oracle and/or its affiliates.\par
Copyright \copyright{} 2011, 2017 Intel Corporation.\par}
\end{center}
\clearpage
"""


def cmd_gen() -> int:
    extract()
    prepare_images()
    write_preamble()
    UNITS.mkdir(parents=True, exist_ok=True)
    units = []
    for name in spine():
        if name in SKIP_FILES:
            continue
        if not name.endswith((".html", ".xhtml")):
            continue
        root = load(name)
        lines, kind, _ = render_unit(name, root)
        if not lines:
            continue
        stem = "fm_cover" if name == "index.html" else Path(name).stem
        (UNITS / f"{stem}.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")
        zh, en = unit_title(root)
        units.append((stem, kind, zh, en))
    make_book(units)
    (TEX / "frontmatter.tex").write_text(FRONTMATTER, encoding="utf-8")
    (TEX / "units.json").write_text(json.dumps(units, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {len(units)} unit files to {UNITS}")
    return 0


def cmd_stats() -> int:
    units = json.loads((TEX / "units.json").read_text(encoding="utf-8"))
    from collections import Counter

    kinds = Counter(k for _, k, _, _ in units)
    print(f"units {len(units)}: {dict(kinds)}")
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "gen"
    if cmd == "gen":
        raise SystemExit(cmd_gen())
    if cmd == "stats":
        raise SystemExit(cmd_stats())
    raise SystemExit(f"unknown command {cmd}")
