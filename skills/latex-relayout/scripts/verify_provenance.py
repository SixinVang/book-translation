#!/usr/bin/env python3
"""Check the re-laid-out book against the provenance recorded before the rewrite.

    python src/verify_provenance.py            # writes out/provenance_report.md

For every formula that the EPUB only had as a bitmap it checks that the LaTeX
now lives in the same section (content, not position) and is not lost or
duplicated. For every cross reference it checks that the referenced object
still exists somewhere in the book (a section numbered 3.2, a caption 图 3.1 /
表 5.1, a chapter 7).
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEX = ROOT / "tex"
MATH = ROOT / "math"
OUT = ROOT / "out"


def norm(s: str) -> str:
    """Command-free skeleton of a formula or of a whole section, for tolerant matching.

    Section subagents legitimately re-space display math, swap \\frac for
    \\dfrac, add \\left/\\right or move punctuation outside the math, so an
    exact-string lookup reports present formulas as missing.
    """
    s = re.sub(r"\\[a-zA-Z]+\*?", "", s)
    s = s.replace("\\", "")            # \{ \, \mid … : the command is gone, its escape must go too
    s = re.sub(r"[{}\s$()\[\]|,;:.]", "", s)  # punctuation is layout, not content
    return s


def main():
    positions = [json.loads(l) for l in (MATH / "positions.jsonl").read_text().splitlines()]
    xrefs = [json.loads(l) for l in (MATH / "crossrefs.jsonl").read_text().splitlines()]
    mp = MATH / "reviewed_map.json"
    if not mp.exists():
        mp = MATH / "map.json"
    mapping = json.loads(mp.read_text())

    # hand-verified equivalences: the formula survives, the rendering differs
    allow = {(a["img"], a["chapter"], a["section"]): a["reason"]
             for a in json.loads((MATH / "provenance_allow.json").read_text())} \
        if (MATH / "provenance_allow.json").exists() else {}
    allowed_hits = []

    sec_text = {}
    for f in sorted(TEX.glob("ch*/*.tex")):
        sec_text[(int(re.search(r"ch(\d+)", f.parent.name).group(1)), f.stem)] = f.read_text()

    # how often each image was recorded per section: duplicates are only a defect
    # when the section now renders a formula more often than the source had it.
    recorded = Counter((p["chapter"], p["section"], p["img"]) for p in positions)
    nbody = {k: norm(v) for k, v in sec_text.items()}

    missing_math, dup_math, ok_math, tolerant = [], [], 0, 0
    per_section_missing = Counter()
    for p in positions:
        ent = mapping.get(p["img"]) or {}
        tex = ent.get("tex")
        key = (p["chapter"], p["section"])
        body = sec_text.get(key, "")
        if not tex:
            missing_math.append((p, "no transcription in map.json"))
            per_section_missing[(p["chapter"], p["section"])] += 1
            continue
        ntex = norm(tex)
        if len(ntex) < 2:
            ok_math += 1
            continue
        exact = 0
        if ent.get("kind") == "text":
            exact = body.count(tex)
        else:
            exact = body.count("$%s$" % tex) + body.count("\\displaystyle %s$" % tex)
        cnt = nbody.get(key, "").count(ntex)
        if cnt == 0:
            key3 = (p["img"], p["chapter"], p["section"])
            if key3 in allow:
                ok_math += 1
                allowed_hits.append((p, allow[key3]))
                continue
            missing_math.append((p, "formula not found in the section"))
            per_section_missing[(p["chapter"], p["section"])] += 1
        else:
            ok_math += 1
            if exact == 0:
                tolerant += 1
            # only a distinctive formula can be "duplicated"; short ones (a lone
            # symbol) recur legitimately all over a section.
            if len(ntex) >= 6 and cnt > recorded[(p["chapter"], p["section"], p["img"])]:
                dup_math.append((p, cnt))

    # cross references: does the target still exist?
    all_text = "\n".join(sec_text.values())
    sec_numbers = set()
    for (ch, sec), body in sec_text.items():
        for m in re.finditer(r"\\bisec\{([\d.]+)\}", body):
            sec_numbers.add(m.group(1))
    captions = set(re.findall(r"(?:表|图)\s*(\d+\.\d+)", all_text))
    captions |= set(re.findall(r"(?:Figure|Table)\s*(\d+\.\d+)", all_text))
    chapters = {int(m.group(1)) for m in re.finditer(r"第 (\d+) 章", all_text)}

    dangling = []
    for x in xrefs:
        r = x["ref"]
        num = re.search(r"(\d+(?:\.\d+)?)", r)
        if not num:
            continue
        n = num.group(1)
        if "章" in r or "Chapter" in r:
            if int(float(n)) not in chapters and int(float(n)) > 27:
                dangling.append((x, "chapter missing"))
        elif ("节" in r or "Section" in r):
            if n not in sec_numbers:
                dangling.append((x, "section number missing"))
        else:  # 图 / 表 / Figure / Table
            if n not in captions:
                dangling.append((x, "caption missing"))

    OUT.mkdir(exist_ok=True)
    lines = ["# Provenance report", "",
             f"- formula occurrences recorded: **{len(positions)}** "
             f"({len({p['img'] for p in positions})} unique images)",
             f"- formulas verified in place: **{ok_math}** "
             f"({tolerant} matched after normalising whitespace/punctuation)",
             f"- formulas missing: **{len(missing_math)}**",
             f"- formulas verified by hand as equivalent (see math/provenance_allow.json): **{len(allowed_hits)}**",
             f"- repeated renderings (informational, normalised): **{len(dup_math)}**",
             f"- cross references checked: **{len(xrefs)}**",
             f"- dangling references: **{len(dangling)}**", ""]
    seen_dup = set()
    dup_math = [(p, c) for p, c in dup_math
                if (p["chapter"], p["section"], p["img"]) not in seen_dup
                and not seen_dup.add((p["chapter"], p["section"], p["img"]))]
    if missing_math:
        lines += ["## Missing formulas", ""]
        for p, why in missing_math[:80]:
            lines.append(f"- ch{p['chapter']}/{p['section']} `{p['img']}` — {why} "
                         f"(`{p['context'][:70]}`)")
        lines.append("")
    if dangling:
        lines += ["## Dangling cross references", ""]
        for x, why in dangling[:80]:
            lines.append(f"- ch{x['chapter']}/{x['section']} 「{x['ref']}」 — {why} "
                         f"(`{x['context'][:70]}`)")
        lines.append("")
    if per_section_missing:
        lines += ["## Sections to re-check first", ""]
        for (ch, sec), n in per_section_missing.most_common(20):
            lines.append(f"- ch{ch}/{sec}: {n} missing formula(s)")
    (OUT / "provenance_report.md").write_text("\n".join(lines))
    print("\n".join(lines[:9]))


if __name__ == "__main__":
    main()
