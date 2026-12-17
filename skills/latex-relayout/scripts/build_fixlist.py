#!/usr/bin/env python3
"""Turn the phase-3 reviewer reports into per-file fix briefs.

Reads  out/verify/*.md      (81 reviewer reports)
Writes out/fixlist/<chNN-secMM>.md   one brief per file named by a finding
Writes out/fixlist/index.tsv         file, P1 count, P2 count, note count
       out/fixlist/units.json        ordered unit list (P1 files first)

Usage: python3 src/build_fixlist.py
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERIFY = ROOT / "out" / "verify"
FIX = ROOT / "out" / "fixlist"
FILE = re.compile(r"tex/(ch\d+/sec\d+)\.tex")


def main() -> None:
    FIX.mkdir(parents=True, exist_ok=True)
    findings: dict[str, list[tuple[str, str]]] = defaultdict(list)
    seen: set[tuple[str, str]] = set()

    for report in sorted(VERIFY.glob("*.md")):
        if report.name == "SUMMARY.md":
            continue
        unit = report.stem
        in_defects = False
        for line in report.read_text().splitlines():
            low = line.strip().lower()
            if low.startswith("defects"):
                in_defects = True
                continue
            if not in_defects:
                continue
            if line.startswith("OPEN") or line.startswith("## ") or line.startswith("| "):
                in_defects = False
                continue
            t = line.strip()
            if not t.startswith("-"):
                continue
            severity = "P1" if t.startswith("- P1") else ("P2" if t.startswith("- P2") else "note")
            text = re.sub(r"^- (P[12] )?", "", t).strip()
            targets = FILE.findall(text)
            if not targets:
                continue
            key = (targets[0], text[:80])
            if key in seen:
                continue
            seen.add(key)
            # primary attribution only: a finding naming several files belongs to
            # the first (reviewers cross-reference precedent sections by design)
            findings[targets[0]].append((severity, f"[{unit}] {text}"))

    units = []
    for f, items in findings.items():
        p1 = sum(1 for s, _ in items if s == "P1")
        p2 = sum(1 for s, _ in items if s == "P2")
        note = len(items) - p1 - p2
        units.append((f, p1, p2, note))
    units.sort(key=lambda u: (-u[1], -u[2], u[0]))

    for f, p1, p2, note in units:
        items = findings[f]
        items.sort(key=lambda it: (it[0] != "P1", it[0] != "P2"))
        body = [f"# Fix brief — tex/{f}.tex", "",
                f"{len(items)} reviewer finding(s): {p1} P1, {p2} P2, {note} note.", "",
                "Every line below was reported by a phase-3 reviewer against this file.",
                "Read it, check it against the file, fix it if it is real, and log what you",
                "did in `tex/" + f + ".issues.md` (append, do not rewrite the log).", "",
                "Already normalised by the orchestrator, verify before touching:",
                "- table specs `>{{\\hsize=…}}X` → `>{\\hsize=…}X` (128 fixed)",
                "- Chinese refs `第7章` / `第3.1节` → `第 7 章` / `第 3.1 节` (225 fixed)",
                "", "## Findings", ""]
        for sev, text in items:
            body.append(f"- **{sev}** {text}")
        body += ["", "## Rules", "",
                 "- Edit only this file and its `.issues.md`. Do not run LaTeX, do not open rex panes.",
                 "- Keep the bilingual structure: no paragraph, list item, table row, figure,",
                 "  caption or callout body may be dropped.",
                 "- A finding that is wrong or already handled: say so in the log, change nothing.",
                 "- Finish by running `python3 src/check_defects.py tex/" + f + ".tex` — it must print",
                 "  `TOTAL 0 findings in 1 files`.", ""]
        (FIX / (f.replace("/", "-") + ".md")).write_text("\n".join(body))

    (FIX / "units.json").write_text(json.dumps({"units": [u[0] for u in units]}))
    with (FIX / "index.tsv").open("w") as fh:
        fh.write("file\tP1\tP2\tnote\n")
        for f, p1, p2, note in units:
            fh.write(f"{f}\t{p1}\t{p2}\t{note}\n")
    print(f"briefs: {len(units)} files, {sum(u[1] for u in units)} P1, {sum(u[2] for u in units)} P2")
    print("first 6:", [u[0] for u in units[:6]])


if __name__ == "__main__":
    main()
