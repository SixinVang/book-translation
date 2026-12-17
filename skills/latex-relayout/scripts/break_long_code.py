#!/usr/bin/env python3
"""Insert breakpoints into long `\\code{...}` tokens.

The house style sets identifiers in Menlo with `\\code{}`; a 60-character
identifier such as `us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax`
is a single unbreakable box and overflows the measure by up to 112 pt. This adds
`\\allowbreak{}` after `-`, `.`, `:`, `/` inside such a token, which is where a
reader would break it anyway. Tokens that already carry `\\allowbreak` are left
alone.

Usage: python3 src/break_long_code.py [--dry-run] [--min 24]
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEX = ROOT / "tex"
START = re.compile(r"\\code\{")
BREAKABLE = ("-", ".", ":", "/")


def brace_slice_ok(s: str) -> bool:
    return True


RUN = 14  # an unbroken letter run longer than this overflows a narrow cell


def fix_token(tok: str) -> str:
    """Break after -, ., :, / and at camel-case humps (Revenue|From|Contract).

    Applied to every long unbroken run, even when the token already carries
    \\allowbreak next to a short argument list — that is the case that survived
    the first pass (LatentFactorForecastPipeline(model, ...)).
    """
    out = []
    prev = ""
    run = 0
    for ch in tok:
        if ch.isalnum() or ch in "_":
            run += 1
        else:
            run = 0
        if ch.isupper() and prev.islower() and run >= 4:
            out.append("\\allowbreak{}")
            run = 1
        out.append(ch)
        if ch in BREAKABLE:
            out.append("\\allowbreak{}")
            run = 0
        prev = ch
    return "".join(out)


def main() -> None:
    dry = "--dry-run" in sys.argv
    mins = 24
    for i, a in enumerate(sys.argv):
        if a == "--min" and i + 1 < len(sys.argv):
            mins = int(sys.argv[i + 1])
    changed_files = 0
    changed_tokens = 0
    for f in sorted(TEX.glob("ch*/*.tex")):
        text = f.read_text()
        parts = re.split(r"(\\begin\{lstlisting\}.*?\\end\{lstlisting\})", text, flags=re.S)
        out = []
        for part in parts:
            if part.startswith("\\begin{lstlisting}"):
                out.append(part)
                continue
            buf, pos = [], 0
            for m in START.finditer(part):
                if m.start() < pos:
                    continue
                j = m.end() - 1
                depth, k = 0, j
                while k < len(part):
                    if part[k] == "{" and (k == 0 or part[k - 1] != "\\"):
                        depth += 1
                    elif part[k] == "}" and part[k - 1] != "\\":
                        depth -= 1
                        if depth == 0:
                            break
                    k += 1
                else:
                    continue
                tok = part[m.end():k]
                if len(tok) < mins:
                    continue
                runs = [len(x) for x in re.split(r"[^0-9A-Za-z]+", tok) if x]
                if not runs or max(runs) <= 18:
                    continue  # narrow enough to fit any cell of the measure
                new = fix_token(tok)
                if new == tok:
                    continue
                changed_tokens += 1
                buf.append(part[pos:m.end()])
                buf.append(new)
                buf.append("}")
                pos = k + 1
            buf.append(part[pos:])
            out.append("".join(buf))
        new_text = "".join(out)
        if new_text != text:
            changed_files += 1
            if not dry:
                f.write_text(new_text)
    print(("DRY RUN — " if dry else "") + f"files: {changed_files}, long code tokens broken: {changed_tokens}")


if __name__ == "__main__":
    main()
