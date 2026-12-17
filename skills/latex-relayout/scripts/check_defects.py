#!/usr/bin/env python3
"""Mechanical defect scan for the latex-relayout workflow.

    python src/check_defects.py tex/            # scan generated sections
    python src/check_defects.py tex/ --json     # machine-readable

Every finding is one line of JSON:
    {"class": "D1", "file": "tex/ch03/sec04.tex", "line": 222,
     "evidence": "...", "fix": "move paragraph out of the table cell"}

The classes are documented in skills/latex-relayout/DEFECTS.md.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

CELL = re.compile(r"\\t[dh]cell\{")
BOLD_LONG = re.compile(r"\\textbf\{")
BAD_TAGS = ("TRANLATION", "TRANSLATION")


def brace_slice(s: str, i: int) -> tuple[str, int]:
    """Return the balanced group starting at s[i] == '{'."""
    assert s[i] == "{"
    depth = 0
    for j in range(i, len(s)):
        if s[j] == "{" and (j == 0 or s[j - 1] != "\\"):
            depth += 1
        elif s[j] == "}" and s[j - 1] != "\\":
            depth -= 1
            if depth == 0:
                return s[i + 1:j], j + 1
    return s[i + 1:], len(s)


def cells_in(line: str):
    out = []
    for m in CELL.finditer(line):
        k = m.end() - 1
        zh, k2 = brace_slice(line, k)
        en = ""
        if k2 < len(line) and line[k2] == "{":
            en, _ = brace_slice(line, k2)
        out.append((zh, en))
    return out


def scan_file(path: Path):
    text = path.read_text()
    lines = text.splitlines()
    problems = []

    def add(cls, line, evidence, fix):
        problems.append({"class": cls, "file": str(path), "line": line,
                         "evidence": evidence[:160], "fix": fix})

    # D6 leftover interleaver artefacts
    for n, ln in enumerate(lines, 1):
        for tag in BAD_TAGS:
            if tag in ln:
                add("D6", n, ln.strip(), "strip the wrapper tag")

    # D1 swallowed table cell / D4 long bold
    for n, ln in enumerate(lines, 1):
        for zh, en in cells_in(ln):
            z = re.sub(r"\\[a-zA-Z]+\{?", "", zh)
            e = re.sub(r"\\[a-zA-Z]+\{?", "", en)
            if len(z) > 90 and len(z) > 3 * max(1, len(e)):
                add("D1", n, zh, "move the paragraph out of the cell, keep the cell as data")
            if len(zh) > 300:
                add("D4", n, zh, "unsplit paragraph inside a cell: split into paragraphs")

    # D2 caption fragment glued in front of the caption number
    for n, ln in enumerate(lines, 1):
        if "multicolumn" not in ln:
            continue
        m = re.search(r"\\color\{accentdark\}(.*?)\\par", ln)
        if not m:
            continue
        cap = m.group(1)
        num = re.search(r"(表|图)\s*\d+\.\d+", cap)
        if num and num.start() > 6:
            add("D2", n, cap[:120], "trim the leaked sentence before the caption number")

    # D3 dangling sentence start / truncated paragraph (chunk boundary damage)
    for n, ln in enumerate(lines, 1):
        m = re.match(r"\\begin\{zhblock\}(的[，。 ]|了的|而，)", ln)
        if m:
            add("D3", n, ln[:120], "merge with the previous paragraph or repair the sentence")
            continue
        m2 = re.match(r"\\begin\{zhblock\}(.{40,})\\end\{zhblock\}", ln)
        if m2:
            plain = re.sub(r"\\[a-zA-Z]+\{?|\}", "", m2.group(1)).strip()
            if plain and not re.search(r"[。！？；：.!?\"”』）)]\s*$", plain):
                add("D3", n, ln[:120],
                    "paragraph ends mid-sentence: the next block continues it")

    # D5 duplicated bilingual pair
    for n in range(1, len(lines) - 1):
        a, b = lines[n - 1], lines[n]
        if a.startswith("\\begin{zhblock}") and b.startswith("\\begin{enblock}"):
            za = re.sub(r"\\[a-zA-Z]+\{?|\}", "", a)[len("beginzhblock"):]
            zb = re.sub(r"\\[a-zA-Z]+\{?|\}", "", b)[len("beginenblock"):]
            if za and za == zb and len(za) > 40:
                add("D5", n, za[:120], "keep one copy only")

    # D7 math bitmap left in output
    for n, ln in enumerate(lines, 1):
        if "\\inlimg" in ln and "TODO(math)" not in ln and "OPEN(math)" not in ln:
            add("D7", n, ln.strip()[:120], "transcribe the formula to LaTeX")

    # D8 bold spanning a whole paragraph
    for n, ln in enumerate(lines, 1):
        if ln.startswith("\\begin{zhblock}\\textbf{") and ln.count("}") > 2 and len(ln) > 200:
            add("D8", n, ln[:120], "drop the strong wrapper leaked from a table cell/heading")

    # D9 empty section (heading only)
    body = [l for l in lines if l.strip() and not l.startswith("%")]
    if len(body) <= 1:
        add("D9", 1, path.name, "section has no body: recover its content from the source")


    # D14 empty callout: the generator used to drop a note/tip body whose payload
    # sat directly in the box (run-in title only), leaving an empty framed box
    for m in re.finditer(r"\\begin\{(notebox|tipbox)\}\{[^}]*\}\{[^}]*\}(.*?)\\end\{\1\}",
                         text, re.S):
        if not m.group(2).strip():
            line = text[: m.start()].count("\n") + 1
            add("D14", line, text[m.start(): m.end()][:100],
                "empty callout: restore its zh/en body from the source slice")

    # D10 table column count drift.
    # The spec must be read brace-aware: `{@{}>{\hsize=...}X...}` has a nested
    # brace on its first character, so a `([^}]*)` capture yields `@{` and the
    # column count silently becomes 0 for every table written in house form.
    in_tab = False
    ncol = None
    for n, ln in enumerate(lines, 1):
        m = re.search(r"\\begin\{xltabular\}\{\\linewidth\}", ln)
        if m:
            spec = ""
            i = m.end()
            if i < len(ln) and ln[i] == "{":
                try:
                    spec, _ = brace_slice(ln, i)
                except Exception:
                    spec = ""
            # drop the >{..} and @{..} modifiers, then count real column letters
            bare, k = "", 0
            while k < len(spec):
                if spec[k] in ">@!<" and k + 1 < len(spec) and spec[k + 1] == "{":
                    try:
                        _, k = brace_slice(spec, k + 1)
                    except Exception:
                        break
                    continue
                bare += spec[k]
                k += 1
            ncol = len(re.findall(r"X|Y|[pmb]\{[^{}]*\}|[lcr]", bare))
            in_tab = bool(ncol)
            continue
        if in_tab and ln.startswith("\\end{xltabular}"):
            in_tab = False
            ncol = None
            continue
        if in_tab and ncol and ln.rstrip().endswith(r"\\") and "&" in ln:
            if "\\multicolumn" in ln and not re.search(r"(?<!\\)&", ln):
                continue  # a spanning cell is allowed to change the count, but a
                          # caption row followed by real cells is still a defect
            got = len(re.findall(r"(?<!\\)&", ln)) + 1
            if got != ncol:
                add("D10", n, ln.strip(), f"row has {got} cells, header has {ncol}")

    # D23 formula layout hygiene (house style): right-aligned aligned rows via
    # leading &&, stray punctuation inside display math.
    aligned_re = re.compile(r"\\begin\{aligned\*?\}(.*?)\\end\{aligned\*?\}", re.S)
    for m in aligned_re.finditer(text):
        base_line = text[:m.start()].count("\n") + 1
        for row in m.group(1).split("\\\\"):
            if row.strip().startswith("&&"):
                add("D23", base_line, row.strip()[:120],
                    "re-layout as left-aligned aligned (no leading && to imitate right alignment)")
    for m in re.finditer(r"\\equiv\s*,", text):
        add("D23", text[:m.start()].count("\n") + 1,
            text[max(0, m.start() - 30):m.end() + 30].replace("\n", " "),
            "remove the stray comma after \\equiv")
    for m in re.finditer(r",\s*\\cap\s*\\(?:ldots|cdots)", text):
        add("D23", text[:m.start()].count("\n") + 1,
            text[max(0, m.start() - 30):m.end() + 30].replace("\n", " "),
            "remove the comma before \\cap")

    # D24 unbalanced unescaped braces inside a display formula.
    disp_re = re.compile(
        r"\\begin\{(equation\*?|align\*?|gather\*?|multline\*?)\}.*?\\end\{\1\}"
        r"|\\\[(.*?)\\\]", re.S)
    for m in disp_re.finditer(text):
        block = m.group(0)
        depth = 0
        i = 0
        bad = False
        while i < len(block):
            c = block[i]
            if c == "\\" and i + 1 < len(block):
                nxt = block[i + 1]
                if nxt in "{}" or nxt == "\\":
                    i += 2
                    continue
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth < 0:
                    bad = True
                    break
            i += 1
        if bad or depth != 0:
            add("D24", text[:m.start()].count("\n") + 1,
                block.replace("\n", " ")[:120],
                "fix unbalanced unescaped braces in the display formula")
    return problems


def scan_log(log: Path):
    """D11 layout overflow, from the LaTeX log."""
    out = []
    if not log.exists():
        return out
    txt = log.read_text(errors="ignore")
    for m in re.finditer(r"Overfull \\hbox \(([\d.]+)pt too wide\)[^\n]*\n?(?:[^\n]*\n)?", txt):
        if float(m.group(1)) < 5.0:
            continue  # sub-5pt overfull boxes are CJK justification noise, not defects
        out.append({"class": "D11", "file": str(log), "line": 0,
                    "evidence": m.group(0).strip()[:160],
                    "fix": "shorten/split the line, table or formula"})
    return out


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "tex")
    as_json = "--json" in sys.argv
    skip_names = {"preamble.tex", "preamble_resolved.tex", "book.tex", "sample.tex"}
    if root.is_file():
        files = [root]
    else:
        files = [p for p in sorted(root.rglob("*.tex"))
                 if "tex.baseline" not in p.parts and p.name not in skip_names]
    problems = []
    for f in files:
        problems += scan_file(f)
    if not root.is_file():  # the build log is a whole-book signal, not a per-section one
        log = Path("out/book.log")
        if not log.exists():
            log = Path(__file__).resolve().parent.parent / "out" / "book.log"
        problems += scan_log(log)
    if as_json:
        for p in problems:
            print(json.dumps(p, ensure_ascii=False))
    else:
        by = {}
        for p in problems:
            by.setdefault(p["class"], []).append(p)
        for cls in sorted(by):
            print(f"\n{cls}  ({len(by[cls])})")
            for p in by[cls][:8]:
                print(f"  {Path(p['file']).name}:{p['line']}  {p['evidence'][:100]}")
        print(f"\nTOTAL {len(problems)} findings in {len(files)} files")


if __name__ == "__main__":
    main()
