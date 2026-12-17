#!/usr/bin/env python3
"""Derive a Chinese-only edition from the bilingual sources.

Reads  tex/        (untouched)
Writes tex-zh/     (same structure, English halves removed)
       out-zh/     (build directory)

Rules
  * drop every `enblock` environment (the English source paragraph);
  * keep the Chinese argument of every bilingual macro and pass an empty
    English argument, which the generated `tex-zh/preamble.tex` skips:
    \\bili, \\bisec, \\bisub, \\bichap, \\bimatter, \\thcell, \\tdcell,
    \\bitabcaption, \\bifig, \\tabcaption, notebox/tipbox titles;
  * `\\code`, `\\kw`, `\\screenkw`, `\\zhit`, math and images are untouched.

Usage: python3 src/make_zh_edition.py [--report]
"""
from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "tex"
DST = ROOT / "tex-zh"

# macro -> (n_args, indices to keep, indices to blank)
RULES = {
    r"\bili":          (2, [0], [1]),
    r"\bisec":         (3, [0, 2], [1]),
    r"\bisub":         (3, [0, 2], [1]),
    r"\bichap":        (3, [0, 2], [1]),
    r"\bimatter":      (2, [0], [1]),
    r"\thcell":        (2, [0], [1]),
    r"\tdcell":        (2, [0], [1]),
    r"\bitabcaption":  (2, [0], [1]),
    r"\bifig":         (3, [0, 1], [2]),
    r"\tabcaption":    (2, [0], [1]),
}
ENV2 = {r"\begin{notebox}": 2, r"\begin{tipbox}": 2}  # {zh}{en}


def groups(s: str, i: int):
    """Yield (start, end, content) of consecutive {...} groups starting at i."""
    out = []
    while i < len(s) and s[i] == "{":
        depth, j = 0, i
        while j < len(s):
            c = s[j]
            if c == "{" and (j == 0 or s[j - 1] != "\\"):
                depth += 1
            elif c == "}" and s[j - 1] != "\\":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        if j >= len(s):
            break
        out.append((i, j + 1, s[i + 1:j]))
        i = j + 1
        while i < len(s) and s[i] in " \t":
            i += 1
    return out


def rewrite_macros(text: str) -> tuple[str, int]:
    changed = 0
    for name, (n, keep, blank) in RULES.items():
        pos = 0
        while True:
            k = text.find(name + "{", pos)
            if k < 0:
                break
            # skip lookalikes: \bili must not match inside \bilinear
            after = text[k + len(name): k + len(name) + 1]
            if after != "{":
                pos = k + len(name)
                continue
            gs = groups(text, k + len(name))
            if len(gs) < n:
                pos = k + len(name)
                continue
            body = []
            for idx, (gs_start, gs_end, content) in enumerate(gs[:n]):
                body.append("{}" if idx in blank else "{" + content + "}")
            new = name + "".join(body)
            text = text[:k] + new + text[gs[n - 1][1]:]
            changed += 1
            pos = k + len(new)
    return text, changed


def rewrite_envs(text: str) -> tuple[str, int]:
    changed = 0
    for name, n in ENV2.items():
        pos = 0
        while True:
            k = text.find(name, pos)
            if k < 0:
                break
            gs = groups(text, k + len(name))
            if len(gs) < n:
                pos = k + len(name)
                continue
            parts = [name]
            for idx, (_, _, content) in enumerate(gs[:n]):
                parts.append("{}" if idx == 1 else "{" + content + "}")
            new = "".join(parts)
            text = text[:k] + new + text[gs[n - 1][1]:]
            changed += 1
            pos = k + len(new)
    return text, changed


def drop_enblocks(text: str) -> tuple[str, int]:
    pat = re.compile(r"\\begin\{enblock\}.*?\\end\{enblock\}\s*", re.S)
    n = len(pat.findall(text))
    return pat.sub("", text), n


GUARD = {
    # macro definition -> guarded replacement (empty #2 prints nothing)
    r"""\newcommand{\bili}[2]{\begin{zhblock}#1\end{zhblock}%
  \par\nopagebreak[3]\vspace{0.30\zhline}\begingroup\enstyle\setlength{\parindent}{0pt}%
  #2\par\endgroup\vspace{0.30\zhline}}""":
    r"""\newcommand{\bili}[2]{\begin{zhblock}#1\end{zhblock}%
  \if\relax\detokenize{#2}\relax\else
  \par\nopagebreak[3]\vspace{0.30\zhline}\begingroup\enstyle\setlength{\parindent}{0pt}%
  #2\par\endgroup\vspace{0.30\zhline}\fi}""",
}


def patch_preamble(text: str) -> str:
    reps = [
        # section / subsection / chapter: skip the grey English line when empty
        (r"\vspace{-0.35em}{\centering\enstyle #2\par}\vspace{0.35em}%",
         r"\if\relax\detokenize{#2}\relax\else\vspace{-0.35em}{\centering\enstyle #2\par}\fi\vspace{0.35em}%"),
        (r"\vspace{-0.30em}{\centering\enstyle #2\par}\vspace{0.30em}%",
         r"\if\relax\detokenize{#2}\relax\else\vspace{-0.30em}{\centering\enstyle #2\par}\fi\vspace{0.30em}%"),
        (r"{\centering\enstyle #2\par}%",
         r"\if\relax\detokenize{#2}\relax\else{\centering\enstyle #2\par}\fi%"),
        (r"\vspace{-0.2em}{\centering\enstyle #2\par}\vspace{0.8em}%",
         r"\if\relax\detokenize{#2}\relax\else\vspace{-0.2em}{\centering\enstyle #2\par}\fi\vspace{0.8em}%"),
        # table cells
        (r"""\newcommand{\thcell}[2]{{\bfseries#1\par}%
  \vspace{1pt}{\linespread{1}\fontsize{7.8}{9.2}\selectfont\color{engray}#2\par}}""",
         r"""\newcommand{\thcell}[2]{{\bfseries#1\par}%
  \if\relax\detokenize{#2}\relax\else\vspace{1pt}{\linespread{1}\fontsize{7.8}{9.2}\selectfont\color{engray}#2\par}\fi}"""),
        (r"""\newcommand{\tdcell}[2]{{\small #1\par}%
  \vspace{0.5pt}{\linespread{1}\fontsize{7.8}{9.2}\selectfont\color{engray}#2\par}}""",
         r"""\newcommand{\tdcell}[2]{{\small #1\par}%
  \if\relax\detokenize{#2}\relax\else\vspace{0.5pt}{\linespread{1}\fontsize{7.8}{9.2}\selectfont\color{engray}#2\par}\fi}"""),
        # table caption row
        (r"""  {\fontsize{8}{10}\selectfont\color{engray}#2\par}\end{minipage}}""",
         r"""  \if\relax\detokenize{#2}\relax\else{\fontsize{8}{10}\selectfont\color{engray}#2\par}\fi\end{minipage}}"""),
        # figure caption
        (r"""    {\bfseries\small #3\par}\vspace{1pt}{\fontsize{8}{10}\selectfont\color{engray}#4\par}""",
         r"""    {\bfseries\small #3\par}\if\relax\detokenize{#4}\relax\else\vspace{1pt}{\fontsize{8}{10}\selectfont\color{engray}#4\par}\fi"""),
    ]
    for a, b in reps:
        if a in text:
            text = text.replace(a, b, 1)
        else:
            print("  ! preamble pattern not found:", a[:60].replace("\n", " "))
    for a, b in GUARD.items():
        if a in text:
            text = text.replace(a, b, 1)
        else:
            print("  ! guard pattern not found:", a[:40])
    return text


def main() -> None:
    report = "--report" in sys.argv
    if DST.exists():
        shutil.rmtree(DST)
    DST.mkdir()
    stats = {"enblocks": 0, "macros": 0, "envs": 0, "files": 0}
    skip = {"sample.tex", "t2.tex", "tb.tex", "kaicmp.tex"}
    for src in sorted(SRC.rglob("*.tex")):
        rel = src.relative_to(SRC)
        if rel.name.startswith("kt") or rel.name in skip or rel.name.endswith(".issues.md"):
            continue
        text = src.read_text()
        if rel.name in ("preamble.tex",):
            text = patch_preamble(text)
        else:
            text, n1 = drop_enblocks(text)
            text, n2 = rewrite_macros(text)
            text, n3 = rewrite_envs(text)
            stats["enblocks"] += n1
            stats["macros"] += n2
            stats["envs"] += n3
        dst = DST / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(text)
        stats["files"] += 1


    # title page: drop the "bilingual" claim from the edition line
    pre = DST / "preamble.tex"
    t = pre.read_text()
    t = t.replace("\\newcommand{\\editionline}{中英双语 · LaTeX 重排版}",
                  "\\newcommand{\\editionline}{LaTeX 重排版}")
    pre.write_text(t)


    # preamble with the font path resolved, exactly like the bilingual build
    pre = (DST / "preamble.tex").read_text()
    (DST / "preamble_resolved.tex").write_text(pre.replace("FONTDIR/", "../fonts/"))

    print(f"tex-zh written: {stats['files']} files, {stats['enblocks']} enblocks removed, "
          f"{stats['macros']} macro calls trimmed, {stats['envs']} callout titles trimmed")

    if report:
        # English paragraphs with no Chinese twin would be lost: list the files
        missing = []
        for src in sorted(SRC.glob("ch*/*.tex")):
            text = src.read_text()
            blocks = re.findall(r"\\begin\{enblock\}(.*?)\\end\{enblock\}", text, re.S)
            for b in blocks:
                if len(b.strip()) > 120:
                    pass
            zh = len(re.findall(r"\\begin\{zhblock\}", text))
            en = len(blocks)
            if en > zh:
                missing.append((str(src.relative_to(SRC)), zh, en))
        print(f"sections where English paragraphs outnumber Chinese: {len(missing)}")
        for m in missing[:20]:
            print("  ", m)


if __name__ == "__main__":
    main()
