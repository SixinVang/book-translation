#!/usr/bin/env python3
"""Final pass: list every English-only body block in the built book and check it
against the EPUB source.

Inputs
  tex/units/*.tex                the LaTeX units that make the PDF
  build/epub/OEBPS/*.html        the bilingual EPUB the units came from
  $BOOK_TMP/book.txt (pdftotext) only used for page numbers

Output
  out/audit/_book_untranslated.json

Categories
  para        a paragraph body (\\bi whose Chinese slot holds English, or a lone
              \\begin{enblock} that reads as prose)
  list        a list item with English only
  heading     \\bisecF / \\bisubF / \\bisubsubF / \\bichapF / \\bimatterF / \\bipartF
              whose Chinese slot holds the English title
  box-title   notebox/tipbox/cautionbox/warnbox whose Chinese title slot is English
  table-head  \\thcell with an empty Chinese slot (header shows English only)
  figure      \\bifig caption whose Chinese slot holds the English caption
  version     \\versionlabel left in English
  glossary    \\glossentry whose Chinese slot has no Chinese (acronym entries)

Each finding also carries an epub_state:
  A  the EPUB has the Chinese at the same structural position -> the generator
     dropped it
  B  the EPUB has no Chinese for this block -> the block was never translated
  C  the text could not be located in the EPUB (escapes/rewrite); manually
     checked items are marked in the report
"""

import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict

UNITS = os.environ.get("BOOK_UNITS", "tex/units")
OEBPS = os.environ.get("BOOK_OEBPS", "build/epub/OEBPS")
PDF_TEXT = os.path.join(os.environ.get("BOOK_TMP", "out/tmp"), "book.txt")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
CJK_WIDE_RE = re.compile(r"[\u4e00-\u9fff\uff0c\u3002\u3001\uff08\uff09\u201c\u201d\uff1a\uff1b\uff01\uff1f]")
WORD_RE = re.compile(r"[A-Za-z][A-Za-z'\u2019-]*")
WS_RE = re.compile(r"\s+")

PROSE = set("""the a an and or of to in on for with is are was were be been being this that
these those from by as at it its if then than which when where will can could may might must
should shall not no you your we our they their them there here such into over under between
each other only also but so do does did has have had use used using see note following above
below before after during while all any some more most both either neither one two three
number support supported supports configure configured configuration file files directory
directories system systems server servers client clients value values set setting default
example following section described additional provide provides require required allow allows
need needs able available specify specified case cases way time times make makes made get gets
given similar same different first last next per via however therefore thus because although
whether through against without within across""".split())
PROSE_MIN = 0.18

SIMPLE_MACROS = r"(?:code|textbf|emph|ph|small|url|textsuperscript|textit|texttt|mbox|hsize|RaggedRight)"
PAIR_TWO = {
    "bi": "para", "bili": "list", "bicont": "para",
    "bisecF": "heading", "bisubF": "heading", "bisubsubF": "heading",
    "bichapF": "heading", "bimatterF": "heading", "bipartF": "heading",
    "notebox": "box-title", "tipbox": "box-title", "cautionbox": "box-title",
    "warnbox": "box-title",
    "thcell": "table-head", "tdcell": "table-head",
    "bitabcaption": "figure", "tabcaption": "figure",
}
CODE_ENVS = ("lstlisting", "verbatim", "alltt")


def read_args(text, i, n):
    args = []
    while len(args) < n:
        while i < len(text) and text[i] in " \t\n":
            i += 1
        if i >= len(text) or text[i] != "{":
            return None, i
        depth, start = 0, i + 1
        while i < len(text):
            c = text[i]
            if c == "\\":
                i += 2
                continue
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        args.append(text[start:i])
        i += 1
    return args, i


def tex_to_plain(s):
    """Flatten LaTeX inline markup to the text the reader sees."""
    s = re.sub(r"\\allowbreak\b", "", s)
    s = re.sub(r"\\([_%&#${}])", r"\1", s)
    prev = None
    while prev != s:
        prev = s
        s = re.sub(r"\\" + SIMPLE_MACROS + r"\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\[A-Za-z]+\*?(\[[^\]]*\])?", " ", s)
    s = s.replace("{", "").replace("}", "")
    return WS_RE.sub(" ", s).strip()


def norm(s, limit=None):
    s = WS_RE.sub(" ", s).strip()
    if limit and len(s) > limit:
        s = s[: limit - 1].rstrip() + "\u2026"
    return s


def prose_ratio(words):
    return sum(1 for w in words if w.lower() in PROSE) / len(words) if words else 0.0


def looks_prose(plain):
    words = WORD_RE.findall(plain)
    return len(words) > 6 and prose_ratio(words) >= PROSE_MIN


def blank_envs(text, names=CODE_ENVS):
    for n in names:
        text = re.sub(r"\\begin\{" + n + r"\}.*?\\end\{" + n + r"\}",
                      lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    return text


def line_of(text, pos):
    return text.count("\n", 0, pos) + 1


def scan_unit(path):
    raw = open(path, encoding="utf-8").read()
    text = blank_envs(raw)
    out = []

    for m in re.finditer(r"\\begin\{enblock\}(.*?)\\end\{enblock\}", text, re.S):
        body = m.group(1)
        plain = tex_to_plain(body)
        if not plain or not looks_prose(plain):
            continue
        cat = "list" if _in_list_item(text, m.start()) else "para"
        out.append({"cat": cat, "line": line_of(text, m.start()),
                    "plain": plain, "raw": norm(body, 300)})

    for name, cat in PAIR_TWO.items():
        for m in re.finditer(r"\\" + name + r"(?![A-Za-z])\s*\{", text):
            args, _ = read_args(text, m.end() - 1, 2)
            if not args or len(args) < 2:
                continue
            zh, en = args
            if CJK_WIDE_RE.search(tex_to_plain(zh)):
                continue
            zh_plain, en_plain = tex_to_plain(zh), tex_to_plain(en)
            if not en_plain.strip():
                continue
            if cat in ("heading", "figure", "box-title", "table-head", "glossary"):
                if not zh_plain.strip() and cat == "table-head":
                    kind = "empty-slot"
                else:
                    kind = "english-in-zh"
                out.append({"cat": cat, "line": line_of(text, m.start()),
                            "plain": zh_plain or en_plain, "kind": kind,
                            "raw": norm(zh, 300)})
            elif looks_prose(en_plain) and not CJK_WIDE_RE.search(en_plain):
                out.append({"cat": cat, "line": line_of(text, m.start()),
                            "plain": zh_plain, "kind": "english-in-zh",
                            "raw": norm(zh, 300)})

    for m in re.finditer(r"\\versionlabel\s*\{", text):
        args, _ = read_args(text, m.end() - 1, 1)
        if not args:
            continue
        if CJK_RE.search(tex_to_plain(args[0])):
            continue
        out.append({"cat": "version", "line": line_of(text, m.start()),
                    "plain": tex_to_plain(args[0]), "kind": "english-in-zh",
                    "raw": args[0]})

    for m in re.finditer(r"\\glossentry\s*\{", text):
        args, _ = read_args(text, m.end() - 1, 2)
        if not args or len(args) < 2:
            continue
        zh = tex_to_plain(args[0])
        if CJK_RE.search(zh) or not zh.strip():
            continue
        out.append({"cat": "glossary", "line": line_of(text, m.start()),
                    "plain": zh, "kind": "english-in-zh", "raw": args[0]})

    for m in re.finditer(r"\\bifig\s*\{", text):
        args, _ = read_args(text, m.end() - 1, 3)
        if not args or len(args) < 3:
            continue
        zh = tex_to_plain(args[1])
        if CJK_RE.search(zh):
            continue
        out.append({"cat": "figure", "line": line_of(text, m.start()),
                    "plain": zh, "kind": "english-in-zh", "raw": args[1]})
    return out


def _in_list_item(text, pos):
    """True when the enblock starts a \\item line."""
    start = text.rfind("\n", 0, pos)
    return text[start:pos].lstrip().startswith("\\item")


# --- EPUB side -------------------------------------------------------------

def local(tag):
    return tag.rsplit("}", 1)[-1]


def classes(el):
    return set((el.get("class") or "").split())


def squash(s):
    return WS_RE.sub("", s)


WRAPPERS = {"bilingual-original", "bilingual-translation"}


SECNUM_RE = re.compile(r"^\d+(?:\.\d+)*\.")
# the tags that carry the text itself; wrappers above them only repeat it
HEADING_LEAF_TAGS = {"p", "h1", "h2", "h3", "h4", "h5", "li", "td", "th", "dt", "dd",
                     "span"}


def translation_sibling(wrapper, parents):
    par = parents.get(wrapper)
    if par is None:
        return None
    kids = list(par)
    for k in kids[kids.index(wrapper) + 1:]:
        if local(k.tag) == "div" and "bilingual-translation" in classes(k):
            return k
    return None


def headed_mirror(sib, tag, prefix):
    """Translation-side element of the same tag starting with the same section
    number, e.g. \"23.1.5.1.\" -> \"23.1.5.1. 整目录迁移\"."""
    for el in sib.iter():
        if local(el.tag) != tag:
            continue
        t = squash("".join(el.itertext())).replace("\xa0", "")
        if t.startswith(prefix):
            return el
    return None


def word_window_fallback(root, plain):
    r"""Last resort for text the generator rewrote (\code inside a sentence): use any
    six-word window of the plain text as the search key."""
    words = [w for w in WORD_RE.findall(plain) if len(w) > 2]
    for i in range(len(words) - 5):
        key = squash("".join(words[i:i + 6]))
        if len(key) < 20:
            continue
        hits = [(len(squash("".join(el.itertext()))), el)
                for el in root.iter() if key in squash("".join(el.itertext()))]
        if hits:
            return min(hits, key=lambda h: h[0])[1]
    return None


def classify(root, plain, parents, tag=None):
    """A = Chinese exists beside this block, B = it does not, C = not located."""
    prefix = None
    m = SECNUM_RE.match(plain.strip())
    if m:
        prefix = squash(m.group(0))
    for n in (48, 30, 20, 12):
        key = squash(tex_to_plain(plain))[:n]
        if len(key) < 8:
            continue
        hits = [(len(squash("".join(el.itertext()))), el)
                for el in root.iter() if key in squash("".join(el.itertext()))]
        if not hits:
            continue
        # a heading or paragraph beats the titlepage/section wrapper that also
        # holds the text - the wrapper's mirror is a much larger container
        leaf = [h for h in hits if local(h[1].tag) in HEADING_LEAF_TAGS]
        _, block = min(leaf or hits, key=lambda h: h[0])
        node, wrapper = block, None
        while node is not None:
            if classes(node) & WRAPPERS:
                wrapper = node
                break
            node = parents.get(node)
        if wrapper is None:
            return "B"
        if "bilingual-translation" in classes(wrapper):
            return "A" if CJK_RE.search("".join(wrapper.itertext())) else "B"
        sib = translation_sibling(wrapper, parents)
        if sib is None:
            return "B"
        # a numbered heading is matched by its number, not by its position
        if prefix:
            mirror = headed_mirror(sib, local(block.tag), prefix)
            if mirror is not None:
                return ("A" if CJK_RE.search("".join(mirror.itertext()))
                        else "B")
        path = []
        n2 = block
        while n2 is not wrapper:
            p2 = parents.get(n2)
            if p2 is None:
                return "B"
            path.append(list(p2).index(n2))
            n2 = p2
        mirror = sib
        for i in reversed(path):
            kids = list(mirror)
            if i >= len(kids):
                return "B"
            mirror = kids[i]
        block_len = len(squash("".join(block.itertext())))
        mirror_len = len(squash("".join(mirror.itertext())))
        if block_len and not (0.3 <= mirror_len / block_len <= 6):
            return "C"  # the mirrored node is a different, much larger container
        return "A" if CJK_RE.search("".join(mirror.itertext())) else "B"
    # the text was rewritten (\code, escapes): retry with a word window
    block = word_window_fallback(root, plain)
    if block is None:
        return "C"
    node, wrapper = block, None
    while node is not None:
        if classes(node) & WRAPPERS:
            wrapper = node
            break
        node = parents.get(node)
    if wrapper is None:
        return "B"
    if "bilingual-translation" in classes(wrapper):
        return "A" if CJK_RE.search("".join(wrapper.itertext())) else "B"
    sib = translation_sibling(wrapper, parents)
    if sib is None:
        return "B"
    return "A" if CJK_RE.search("".join(sib.itertext())) else "B"


def pdf_page_index():
    """plain-text snippet -> 1-based PDF page, from pdftotext output."""
    pages = open(PDF_TEXT, encoding="utf-8", errors="replace").read().split("\f")
    flat = [(i + 1, dash_fold(squash(p))) for i, p in enumerate(pages)]
    return flat


def dash_fold(s):
    """pdftotext renders `--` as an en dash in these pages; fold both sides."""
    return re.sub(r"[-\u2010-\u2015]+", "-", s)


def lookup_page(flat, plain):
    """PDF page of the text, or None when it is absent or ambiguous (a label that
    occurs hundreds of times cannot be pinned to one page)."""
    k = dash_fold(squash(tex_to_plain(plain))[:40])
    if len(k) < 12:
        return None
    hits = [num for num, txt in flat if k in txt]
    return hits[0] if len(hits) == 1 else None


CODE_ISH_RE = re.compile(r"^[\w./{}$|<>\[\]\-=:,' ]+$")
LABEL_WORDS = {"option", "description", "information", "detail", "shell", "values",
               "usage", "output", "module parameter", "default value"}


def is_identifier_text(plain):
    """True for command synopses, paths and parameter names: no prose marker."""
    words = WORD_RE.findall(plain)
    if looks_prose(plain):
        return False
    return all(re.fullmatch(r"[\w./{}$|<>\[\]\-=:,'()\u2019-]+", w) for w in words)


def is_prose_heading(plain):
    """A heading is prose (and so should be translated) when, after its section
    number, it has a capitalised word that is not an acronym and, for multi-word
    titles, no command/underscore shape."""
    body = SECNUM_RE.sub("", plain.strip()).strip() or plain.strip()
    tokens = [t for t in re.split(r"\s+", body) if re.search(r"[A-Za-z]", t)]
    if any(t.lower() in PROSE for t in tokens):
        return True
    if len(tokens) < 2:
        return False
    shaped = [t for t in tokens if "_" in t or "." in t or t.islower()]
    caps = [t for t in tokens if t[:1].isupper() and not t.isupper()]
    return len(caps) >= 2 and not shaped


# table-header cells whose Chinese slot is empty. Some are identifiers that are
# correctly kept in English; those stay P3, real labels move to P2.
TABLE_HEAD_NOTES = {
    "shell": ("P3", "EPUB 表头也保留 Shell，属正常"),
    "mds": ("P3", "缩写/标识符，属正常"),
}


def severity(hits):
    """P1 = a whole run of body blocks lost its Chinese; P2 = isolated prose or a
    table header row; P3 = labels, captions, acronyms, command names."""
    body = sum(1 for h in hits if h["cat"] in ("para", "list"))
    for h in hits:
        cat = h["cat"]
        if cat in ("para", "list"):
            if is_identifier_text(h["plain"]):
                h["sev"] = "P3"
                h["note"] = "代码/标识符形态，属正常"
            else:
                h["sev"] = "P1" if body >= 2 else "P2"
        elif cat == "heading":
            if h["epub_state"] == "A":
                h["sev"] = "P1" if (body >= 2 or len(hits) >= 3) else "P2"
            elif is_prose_heading(h["plain"]):
                h["sev"] = "P2"
                h["note"] = "标题在 EPUB 中亦为英文，属引擎未译"
            else:
                h["sev"] = "P3"
                h["note"] = "标题本身是命令/参数名，属正常"
        elif cat == "box-title":
            h["sev"] = "P3"
        elif cat == "table-head":
            low = h["plain"].strip().lower()
            if low in TABLE_HEAD_NOTES:
                h["sev"], h["note"] = TABLE_HEAD_NOTES[low]
            elif low in LABEL_WORDS:
                h["sev"] = "P2"
                h["note"] = "表头中文缺失，整列只剩英文"
            else:
                h["sev"] = "P3"
                h["note"] = "标识符/缩写，属正常"
        elif cat in ("figure", "version", "glossary"):
            h["sev"] = "P3"
            h["note"] = {
                "figure": "图注中文缺失，只剩英文",
                "version": "版本标签未译，同类多数为「Lustre 2.x 中引入」",
                "glossary": "术语缩写，保留英文属正常",
            }[cat]
    return hits


# (file, line) -> state, for the few rows where the matching text was rewritten
# by docbook2tex and could not be located automatically. Each entry was checked
# by hand in the EPUB (see the evidence column in the report).
MANUAL_STATE = {
    ("ch09.tex", 342): "A",      # ch09.html: 可以在动态发现运行期间手动配置对端
    ("ch09.tex", 358): "A",      # ch09.html: 按需启动动态发现协议
    ("ch09s04.tex", 45): "A",    # ch09s04.html: 将显示明确的警告
    ("ch34s05.tex", 113): "A", ("ch34s05.tex", 116): "A",
    ("ch34s05.tex", 181): "A", ("ch34s05.tex", 184): "A",
    ("ch36s04.tex", 169): "A", ("ch36s04.tex", 172): "A",
    ("ch36s04.tex", 537): "A", ("ch36s04.tex", 540): "A",
}


def main():
    files = sorted(f for f in os.listdir(UNITS) if f.endswith(".tex"))
    trees, parents = {}, {}
    for f in os.listdir(OEBPS):
        if f.endswith((".html", ".xhtml")):
            root = ET.parse(os.path.join(OEBPS, f)).getroot()
            trees[f] = root
            parents[f] = {c: p for p in root.iter() for c in p}
    flat = pdf_page_index()

    result = {}
    for f in files:
        hits = scan_unit(os.path.join(UNITS, f))
        if not hits:
            continue
        html = f[:-4] + ".html"
        root = trees.get(html)
        for h in hits:
            h["epub_state"] = (classify(root, h["plain"], parents[html], h.get("tag"))
                               if root is not None else "C")
            h["epub_state"] = MANUAL_STATE.get((f, h["line"]), h["epub_state"])
            h["page"] = lookup_page(flat, h["plain"])
            h.setdefault("note", "")
        result[f] = severity(hits)
    json.dump(result, open("out/audit/_book_untranslated.json", "w"),
              ensure_ascii=False, indent=1)

    print("total findings:", sum(len(v) for v in result.values()),
          "files:", len(result))
    print("by category:", dict(Counter(h["cat"] for v in result.values() for h in v)))
    print("by epub_state:", dict(Counter(h["epub_state"] for v in result.values() for h in v)))
    per = defaultdict(Counter)
    for f, v in result.items():
        for h in v:
            per[f][h["cat"]] += 1
    for f in sorted(per, key=lambda x: -sum(per[x].values())):
        print(f"{sum(per[f].values()):4d} {f:16s} {dict(per[f])}")


if __name__ == "__main__":
    main()
