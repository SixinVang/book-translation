#!/usr/bin/env python3
"""Backfill reviewed LaTeX formulas into tex files.

Replaces \\inlimg{<height>}{<image>} with $tex$ (inline) or \\[tex\\] (display)
using math/reviewed_map.json. Idempotent, dry-run supported.

Usage:
  python backfill_latex.py --tex-dir work/<slug>/tex --map work/<slug>/math/reviewed_map.json
  python backfill_latex.py ... --dry-run --report math/backfill_report.md --positions math/backfill_positions.jsonl
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

INLIMG = re.compile(r"\\inlimg\{([0-9.]+)\}\{([^}]+)\}")
PLACEHOLDER = re.compile(r"⟦(display)?⟧?([^⟦⟧\n]+?)⟧")  # rough: ⟦id⟧ / ⟦display⟧id⟧


def eligible(entry: dict) -> tuple[bool, str]:
    rs = (entry.get("review_status") or "").strip().lower()
    kind = (entry.get("kind") or "").strip().lower()
    tex = (entry.get("tex") or "").strip()
    if rs in ("reject", "open"):
        return False, f"review_status={rs}"
    if kind in ("open", "skip"):
        return False, f"kind={kind}"
    if kind not in ("inline", "display", "text"):
        return False, f"unknown kind={kind!r}"
    if not tex:
        return False, "empty tex"
    return True, ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tex-dir", required=True)
    ap.add_argument("--map", required=True)
    ap.add_argument("--report", default=None)
    ap.add_argument("--positions", default=None)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--all-files", action="store_true")
    ap.add_argument("--only-files", default=None, help="comma-separated basenames")
    ap.add_argument("--only-glob", default=None)
    ap.add_argument("--placeholders", action="store_true")
    args = ap.parse_args()

    tex_dir = Path(args.tex_dir)
    m = json.loads(Path(args.map).read_text(encoding="utf-8"))

    # build lookups by image name and by bare id
    by_image = {}
    by_id = {}
    for k, v in m.items():
        e = dict(v or {})
        img = e.get("image") or k
        e["_key"] = k
        by_image[Path(img).name] = e
        by_id[k] = e
        by_id[Path(img).name] = e

    only = None
    if args.only_files:
        only = {x.strip() for x in args.only_files.split(",") if x.strip()}
    glob_pat = args.only_glob

    skip_names = {"preamble.tex", "preamble_resolved.tex", "book.tex", "sample.tex"}
    files = []
    for p in sorted(tex_dir.rglob("*.tex")):
        if only is not None and p.name not in only and str(p.relative_to(tex_dir)) not in only:
            continue
        if glob_pat and not p.match(glob_pat):
            continue
        if not args.all_files and p.name in skip_names:
            continue
        files.append(p)

    total_replaced = 0
    total_left = 0
    unresolved = {}
    positions = []
    changed_files = []
    for p in files:
        text = p.read_text(encoding="utf-8")
        orig = text
        lines = text.splitlines(keepends=True)
        new_lines = []
        replaced_here = 0
        for ln_no, line in enumerate(lines, 1):
            def repl(mo):
                nonlocal replaced_here
                image = Path(mo.group(2).strip()).name
                e = by_image.get(image)
                if e is None:
                    unresolved.setdefault(image, "not in map")
                    return mo.group(0)
                ok, why = eligible(e)
                if not ok:
                    unresolved.setdefault(image, why)
                    return mo.group(0)
                tex = (e.get("tex") or "").strip()
                kind = (e.get("kind") or "").strip().lower()
                prefix = line[:mo.start()]
                # inside an existing native equation / display delimiters: insert raw math
                in_eq = ("\\begin{equation" in prefix) or ("\\[" in prefix and "\\]" not in prefix.split("\\[")[-1])
                if kind == "text":
                    rep = tex
                elif kind == "display" and in_eq:
                    rep = tex
                elif kind == "display" and tex.lstrip().startswith(("\\begin{", "\\[", "$")):
                    rep = tex
                elif kind == "display":
                    rep = ("\\begin{center}\\begin{adjustbox}{max width=\\linewidth}"
                           "$\\displaystyle " + tex + "$\\end{adjustbox}\\end{center}")
                else:
                    rep = "$" + tex + "$"
                replaced_here += 1
                positions.append({
                    "file": str(p.relative_to(tex_dir)),
                    "line": ln_no,
                    "image": image,
                    "kind": kind,
                    "review_status": e.get("review_status") or "",
                })
                return rep

            nl = INLIMG.sub(repl, line)
            if args.placeholders:
                def prepl(mo):
                    nonlocal replaced_here
                    disp = bool(mo.group(1))
                    ident = mo.group(2).strip()
                    e = by_id.get(ident) or by_image.get(Path(ident).name)
                    if e is None:
                        unresolved.setdefault(ident, "placeholder not in map")
                        return mo.group(0)
                    ok, why = eligible(e)
                    if not ok:
                        unresolved.setdefault(ident, why)
                        return mo.group(0)
                    tex = (e.get("tex") or "").strip()
                    kind = "display" if disp else (e.get("kind") or "inline").strip().lower()
                    replaced_here += 1
                    positions.append({"file": str(p.relative_to(tex_dir)), "line": ln_no,
                                      "image": e.get("image") or ident, "kind": kind,
                                      "review_status": e.get("review_status") or ""})
                    return ("\\[" + tex + "\\]") if kind == "display" else ("$" + tex + "$")
                nl = PLACEHOLDER.sub(prepl, nl)
            new_lines.append(nl)
        new_text = "".join(new_lines)
        left = len(INLIMG.findall(new_text))
        total_left += left
        total_replaced += replaced_here
        if new_text != orig:
            changed_files.append({"file": str(p.relative_to(tex_dir)), "replaced": replaced_here})
            if not args.dry_run:
                p.write_text(new_text, encoding="utf-8")

    lines = ["# Formula backfill report", "",
             f"- mode: {'dry-run' if args.dry_run else 'write'}",
             f"- map: {args.map}",
             f"- tex files scanned: {len(files)}",
             f"- replaced: {total_replaced}",
             f"- files changed: {len(changed_files)}",
             f"- remaining \\inlimg: {total_left}",
             f"- unresolved images/entries: {len(unresolved)}", ""]
    if changed_files:
        lines += ["## Files", "", "| file | replaced |", "|---|---|"]
        for c in changed_files[:500]:
            lines.append(f"| `{c['file']}` | {c['replaced']} |")
        lines.append("")
    if unresolved:
        lines += ["## Unresolved (skipped)", "", "| image/id | reason |", "|---|---|"]
        for k, why in sorted(unresolved.items())[:500]:
            lines.append(f"| `{k}` | {why} |")
        lines.append("")
    report = "\n".join(lines) + "\n"
    if args.report:
        Path(args.report).write_text(report, encoding="utf-8")
    if args.positions:
        with open(args.positions, "w", encoding="utf-8") as fh:
            for rec in positions:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(f"files={len(files)} changed={len(changed_files)} replaced={total_replaced} "
          f"remaining_inlimg={total_left} unresolved={len(unresolved)} "
          f"mode={'dry-run' if args.dry_run else 'write'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
