#!/usr/bin/env python3
"""Turn the aligned source / translation Markdown pair into LaTeX body text.

The Markdown pair is produced by translate.py from src/book.en.md: the engine
copies the block skeleton byte for byte and only replaces translatable segment
text, so both files must have the same block sequence. This script parses both
with the same block grammar, asserts that the sequences match, and emits one
`tex/body.tex` that serves both editions through the `\\ifbi` switch.

Inline code spans in the source carry LaTeX math (they are protected from
translation by the engine); they become `$...$`, and a paragraph that is one
code span becomes a display equation.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

# Path-only adaptation: BOOK_ROOT (per-book work dir) comes from env; markdown pair lives in <root>/src/.
import os as _os
BOOK_ROOT = Path(_os.environ.get("BOOK_ROOT", str(Path(__file__).resolve().parent.parent)))
ROOT = BOOK_ROOT / "src"
EN = ROOT / "book.en.md"
ZH = ROOT / "book.zh.md"
OUTDIR = BOOK_ROOT / "tex"

FENCE = re.compile(r"^`(.+)`$")
LINK = re.compile(r"\[([^\]]*)\]\(([^)\s]+)\)")
TICK = re.compile(r"`([^`]*)`")
OL_ITEM = re.compile(r"^(\d+)\.\s+(.*)$")


@dataclass
class Block:
    kind: str                      # h1 h2 h3 p ul ol table
    text: str = ""
    items: List[str] = field(default_factory=list)
    rows: List[List[str]] = field(default_factory=list)


def parse(md: str) -> List[Block]:
    blocks: List[Block] = []
    lines = md.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        s = line.strip()
        if not s:
            i += 1
            continue
        if s.startswith("#"):
            level = len(s) - len(s.lstrip("#"))
            blocks.append(Block(f"h{min(level,3)}", s[level:].strip()))
            i += 1
            continue
        if s.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                row = lines[i].strip().strip("|")
                cells = [c.strip() for c in row.split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            blocks.append(Block("table", rows=rows))
            continue
        if s.startswith("- "):
            items = []
            while i < len(lines) and lines[i].strip().startswith("- "):
                items.append(lines[i].strip()[2:].strip())
                i += 1
            blocks.append(Block("ul", items=items))
            continue
        m = OL_ITEM.match(s)
        if m:
            items = []
            while i < len(lines):
                mm = OL_ITEM.match(lines[i].strip())
                if not mm:
                    break
                items.append(mm.group(2).strip())
                i += 1
            blocks.append(Block("ol", items=items))
            continue
        para = []
        while i < len(lines) and lines[i].strip() and not lines[i].strip().startswith(
            ("#", "|", "- ")
        ) and not OL_ITEM.match(lines[i].strip()):
            para.append(lines[i].strip())
            i += 1
        blocks.append(Block("p", " ".join(para)))
    return blocks


SPECIALS = {
    "\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "#": r"\#",
    "_": r"\_", "$": r"\$", "{": r"\{", "}": r"\}",
    "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
}


def esc(t: str) -> str:
    return "".join(SPECIALS.get(c, c) for c in t)


def inline(text: str, *, zh: bool, footnote: bool = False) -> str:
    """Escape prose, keep code spans as math and links as \\href."""
    out = []
    pos = 0
    pattern = re.compile(r"`[^`]*`|\[[^\]]*\]\([^)\s]+\)")
    for m in pattern.finditer(text):
        out.append(esc(text[pos:m.start()]))
        tok = m.group(0)
        if tok.startswith("`"):
            out.append("$" + zh_math(tok[1:-1].strip()) + "$")
        else:
            lm = LINK.fullmatch(tok)
            label = esc(lm.group(1)) if lm else esc(tok)
            url = lm.group(2) if lm else ""
            if lm and lm.group(1) == url:
                # a bare URL as its own label: a footnote in the Chinese text,
                # nothing in the English original (the URL is the same)
                if footnote:
                    mark = (r"\zhfn{\linkurl{"
                            + url.replace("_", r"\_").replace("%", r"\%") + "}}")
                    # Chinese convention: the note mark goes before the closing
                    # punctuation, so move a trailing mark character after it
                    if out and out[-1] and out[-1][-1] in "！？。，；：、":
                        punct = out[-1][-1]
                        out[-1] = out[-1][:-1]
                        out.append(mark + punct)
                    else:
                        out.append(mark)
            else:
                out.append(r"\href{" + url + "}{" + label + "}")
        pos = m.end()
    out.append(esc(text[pos:]))
    s = "".join(out)
    s = s.replace("---", "—").replace("--", "——" if zh else "—")
    return s


# English words carried by \text{} inside math. The math is identical in both
# editions, so the labels are Chinese there; the English wording is kept in the
# source paragraph of the bilingual edition.
MATH_TEXT = {
    "number of outcomes that fulfill criteria": "满足条件的结果数",
    "total number of possible outcomes": "可能结果总数",
    "possible combinations disregarding color": "不考虑颜色时的组合数",
    "criteria is fulfilled": "满足条件",
    "roll is prime": "掷出质数",
    "roll is 1": "掷出 1 点",
    "sum is 7": "和为 7",
    "2 heads and": "2 个正面且",
    "2 heads": "2 个正面",
    "even on first": "第一枚为偶数",
    "odd on second": "第二枚为奇数",
    "on first die": "第一枚骰子为",
    "on second die": "第二枚骰子为",
    "on first": "第一枚为",
    "on second": "第二枚为",
    "flips": "抛掷次数",
    "outcome": "结果",
    "roll": "点数",
    "tail": "个反面",
    "not": "非 ",
    "and": " 且 ",
    "or": " 或 ",
}


ZH_MATH = True


# Whole-formula overrides where a word inside \text{} follows a variable and
# the Chinese word order differs too much for a token swap.
FORMULA_ZH = {
    r"P[x \text{ on first}, y \text{ on second}] = 1/36 = 1/6 \times 1/6 "
    r"= P[x \text{ on first die}] \times P[y \text{ on second die}]":
        r"P[\text{第一枚为 } x, \text{第二枚为 } y] = 1/36 = 1/6 \times 1/6 "
        r"= P[\text{第一枚骰子为 } x] \times P[\text{第二枚骰子为 } y]",
}


def zh_math(body: str) -> str:
    if not ZH_MATH:
        return body
    if body in FORMULA_ZH:
        return FORMULA_ZH[body]

    def sub(m: re.Match) -> str:
        key = m.group(1).strip()
        return "\\text{" + MATH_TEXT.get(key, m.group(1)) + "}"

    return re.sub(r"\\text\{([^{}]*)\}", sub, body)


def is_display(text: str) -> bool:
    return bool(FENCE.fullmatch(text.strip()))


def display_tex(text: str) -> str:
    body = FENCE.fullmatch(text.strip()).group(1).strip()
    return zh_math(body)


def question(text: str) -> tuple[str, str] | None:
    m = re.match(r"^(?:Q\.?:|问[:：])\s*(.+)$", text, re.S)
    if not m:
        return None
    return m.group(1).strip(), text.strip()


def render(en: Block, zh: Block) -> str:
    kind = en.kind
    if kind in ("h1", "h2", "h3"):
        return ""
    if kind == "p":
        if is_display(en.text):
            assert is_display(zh.text), f"display/para mismatch: {zh.text[:40]}"
            return "\\[\n  " + display_tex(zh.text) + "\n\\]\n"
        q = question(en.text)
        if q:
            zt = question(zh.text)
            zh_body = zt[0] if zt else zh.text
            return ("\\biquestion{" + inline(zh_body, zh=True, footnote=True) + "}{"
                    + inline(q[0], zh=False) + "}\n")
        return ("\\bi{" + inline(zh.text, zh=True, footnote=True) + "}{"
                + inline(en.text, zh=False) + "}\n")
    if kind in ("ul", "ol"):
        assert len(en.items) == len(zh.items), (
            f"{kind} item count mismatch: en {len(en.items)} zh {len(zh.items)}")
        env = "itemize" if kind == "ul" else "enumerate"
        body = []
        for e, z in zip(en.items, zh.items):
            if env == "itemize":
                body.append("  \\item \\bili{" + inline(z, zh=True) + "}{" + inline(e, zh=False) + "}")
            else:
                body.append("  \\item \\bi{" + inline(z, zh=True) + "}{" + inline(e, zh=False) + "}")
        return ("\\begin{" + env + "}\n" + "\n".join(body) + "\n\\end{" + env + "}\n")
    if kind == "table":
        return render_table(en, zh)
    raise SystemExit(f"unknown block kind {kind}")


def render_table(en: Block, zh: Block) -> str:
    assert len(en.rows) == len(zh.rows), "table row count mismatch"
    ncol = len(en.rows[0])
    assert all(len(r) == ncol for r in en.rows + zh.rows), "ragged table"
    head_en, head_zh = en.rows[0], zh.rows[0]
    spec = "l" + "c" * (ncol - 1)
    out = ["\\begin{center}", "\\begin{tabular}{" + spec + "}", "\\toprule"]
    cells = []
    for e, z in zip(head_en, head_zh):
        if e == z or not z:
            cells.append("\\textbf{" + inline(e, zh=False) + "}")
        else:
            cells.append("\\thcell{" + inline(z, zh=True) + "}{" + inline(e, zh=False) + "}")
    out.append(" & ".join(cells) + " \\\\")
    out.append("\\midrule")
    for er, zr in zip(en.rows[1:], zh.rows[1:]):
        cells = []
        for e, z in zip(er, zr):
            if e == z or not z:
                cells.append(inline(e, zh=False))
            else:
                cells.append("\\tdcell{" + inline(z, zh=True) + "}{" + inline(e, zh=False) + "}")
        out.append(" & ".join(cells) + " \\\\")
    out += ["\\bottomrule", "\\end{tabular}", "\\end{center}"]
    return "\n".join(out) + "\n"


def emit(name: str) -> int:
    en_blocks = parse(EN.read_text(encoding="utf-8"))
    zh_blocks = parse(ZH.read_text(encoding="utf-8"))
    if len(en_blocks) != len(zh_blocks):
        sys.exit(f"block count mismatch: en {len(en_blocks)} zh {len(zh_blocks)}")
    for i, (a, b) in enumerate(zip(en_blocks, zh_blocks)):
        if a.kind != b.kind:
            sys.exit(f"block {i} kind mismatch: {a.kind} vs {b.kind}: {a.text[:60]!r}")
        if a.kind in ("ul", "ol") and len(a.items) != len(b.items):
            sys.exit(f"block {i} list length mismatch: {len(a.items)} vs {len(b.items)}")
        if a.kind == "table" and len(a.rows) != len(b.rows):
            sys.exit(f"block {i} table row mismatch")
    parts = []
    for idx, (a, b) in enumerate(zip(en_blocks, zh_blocks)):
        nxt = en_blocks[idx + 1] if idx + 1 < len(en_blocks) else None
        if nxt is not None and nxt.kind == "table" and a.kind == "p":
            parts.append("\\needspace{16\\baselineskip}")
        if a.kind == "h2":
            parts.append("\\bisec{" + inline(b.text, zh=True) + "}{" + inline(a.text, zh=False) + "}\n")
        elif a.kind == "h3":
            parts.append("\\bisub{" + inline(b.text, zh=True) + "}{" + inline(a.text, zh=False) + "}\n")
        else:
            chunk = render(a, b)
            if chunk:
                parts.append(chunk)
    out = OUTDIR / name
    out.write_text("% generated by src/md2tex.py from book.en.md + book.zh.md\n"
                   + "\n".join(parts), encoding="utf-8")
    print(f"wrote {out} ({len(parts)} blocks)")
    return 0


def main() -> int:
    global ZH_MATH
    ZH_MATH = True
    emit("body-zh.tex")
    ZH_MATH = False
    emit("body-bi.tex")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
