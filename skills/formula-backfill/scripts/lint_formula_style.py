#!/usr/bin/env python3
"""Deterministic formula-layout lint for reviewed maps and generated tex.

Checks the house style rules that LLM extraction/review can silently violate:

  F1 right_aligned_row   an aligned row starts with ``&&`` (emulating source
                         right-justification; renders ragged-left in our book)
  F2 stray_equiv_comma   ``\\equiv,`` (stray comma after equivalence)
  F3 stray_cap_comma     ``, \\cap \\ldots`` (comma before an intersection)
  F4 unbalanced_braces   unbalanced unescaped { } in a display formula

Usage:
  python lint_formula_style.py --tex-dir work/<slug>/tex --strict
  python lint_formula_style.py --map work/<slug>/math/reviewed_map.json --strict
  python lint_formula_style.py --map MAP --tex-dir TEX --report math/formula_lint.md
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ALIGNED_RE = re.compile(r"\\begin\{aligned\*?\}(.*?)\\end\{aligned\*?\}", re.S)
DISPLAY_RE = re.compile(
    r"\\begin\{(equation\*?|align\*?|gather\*?|multline\*?)\}.*?\\end\{\1\}"
    r"|\\\[(.*?)\\\]"
    r"|\\begin\{center\}.*?\\end\{center\}"
    r"|\\begin\{adjustbox\}.*?\\end\{adjustbox\}",
    re.S,
)
EQUIV_COMMA_RE = re.compile(r"\\equiv\s*,")
CAP_COMMA_RE = re.compile(r",\s*\\cap\s*\\(?:ldots|cdots)")

FIX = {
    "F1": "re-layout as a normal left-aligned aligned block (one leading & per row); "
          "do not use leading && to imitate right-alignment",
    "F2": "remove the stray comma after \\equiv",
    "F3": "remove the comma before \\cap (write a_1 \\cap a_2 \\cap \\cdots)",
    "F4": "fix unbalanced unescaped braces in the formula",
}


def brace_balance(text: str) -> tuple[int, bool]:
    """Return (final_depth, went_negative) counting unescaped TeX braces."""
    depth = 0
    i = 0
    while i < len(text):
        c = text[i]
        if c == "\\" and i + 1 < len(text):
            nxt = text[i + 1]
            if nxt in "{}":
                i += 2
                continue
            if nxt == "\\":
                i += 2
                continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth < 0:
                return depth, True
        i += 1
    return depth, False


def check_tex(tex: str, *, scan_only_display: bool) -> list[tuple[str, int, str]]:
    """Return [(class, line_or_1, evidence)] for a formula tex string."""
    out: list[tuple[str, int, str]] = []

    def line_at(pos: int) -> int:
        return tex[:pos].count("\n") + 1

    for m in ALIGNED_RE.finditer(tex):
        base = m.start()
        for row in m.group(1).split("\\\\"):
            if row.strip().startswith("&&"):
                off = m.group(1).find(row)
                out.append(("F1", line_at(base + off), row.strip()[:120]))

    for m in EQUIV_COMMA_RE.finditer(tex):
        out.append(("F2", line_at(m.start()), tex[max(0, m.start() - 30):m.end() + 30].replace("\n", " ")))

    for m in CAP_COMMA_RE.finditer(tex):
        out.append(("F3", line_at(m.start()), tex[max(0, m.start() - 30):m.end() + 30].replace("\n", " ")))

    if scan_only_display:
        blocks = [m.group(0) for m in DISPLAY_RE.finditer(tex)]
    else:
        blocks = [tex]
    for block in blocks:
        depth, negative = brace_balance(block)
        if negative or depth != 0:
            snippet = block.replace("\n", " ")[:120]
            out.append(("F4", 1, f"brace depth={depth}{' (negative)' if negative else ''}: {snippet}"))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tex-dir", default=None)
    ap.add_argument("--map", default=None)
    ap.add_argument("--report", default=None)
    ap.add_argument("--json", action="store_true", help="emit one JSON line per finding")
    ap.add_argument("--strict", action="store_true", help="exit 1 when findings exist")
    args = ap.parse_args()
    if not args.tex_dir and not args.map:
        ap.error("at least one of --tex-dir / --map is required")

    findings = []
    skip_names = {"preamble.tex", "preamble_resolved.tex", "book.tex", "sample.tex"}
    if args.tex_dir:
        root = Path(args.tex_dir)
        files = [root] if root.is_file() else sorted(root.rglob("*.tex"))
        files = [p for p in files if "tex.baseline" not in p.parts]
        for p in files:
            if p.name in skip_names:
                continue
            text = p.read_text(encoding="utf-8")
            for cls, ln, ev in check_tex(text, scan_only_display=True):
                findings.append({
                    "class": cls, "source": "tex", "id": "",
                    "file": str(p), "line": ln, "evidence": ev, "fix": FIX[cls],
                })

    if args.map:
        mp = Path(args.map)
        m = json.loads(mp.read_text(encoding="utf-8"))
        for key, entry in m.items():
            if not isinstance(entry, dict):
                continue
            tex = (entry.get("tex") or "").strip()
            if not tex:
                continue
            image = entry.get("image") or key
            for cls, _, ev in check_tex(tex, scan_only_display=False):
                findings.append({
                    "class": cls, "source": "map", "id": key,
                    "file": str(mp), "line": 1,
                    "evidence": f"{image}: {ev}", "fix": FIX[cls],
                })

    if args.json:
        for f in findings:
            print(json.dumps(f, ensure_ascii=False))
    else:
        for f in findings:
            loc = f"{f['file']}:{f['line']}" if f["source"] == "tex" else f"{f['file']}#{f['id']}"
            print(f"{f['class']} {loc} {f['evidence']}")
        print(f"formula_style_findings={len(findings)}")

    if args.report:
        lines = ["# Formula style lint report", "",
                 f"- tex dir: {args.tex_dir or '-'}",
                 f"- map: {args.map or '-'}",
                 f"- findings: {len(findings)}", ""]
        if findings:
            lines += ["| class | source | location | evidence | fix |", "|---|---|---|---|---|"]
            for f in findings:
                loc = f"{f['file']}:{f['line']}" if f["source"] == "tex" else f"{f['file']}#{f['id']}"
                ev = str(f["evidence"]).replace("|", "\\|")
                lines.append(f"| {f['class']} | {f['source']} | `{loc}` | {ev} | {f['fix']} |")
            lines.append("")
        Path(args.report).write_text("\n".join(lines) + "\n", encoding="utf-8")

    if args.strict and findings:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
