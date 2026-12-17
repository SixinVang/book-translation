#!/usr/bin/env python3
"""Merge formula review result_NNN.json into reviewed_map.json + review_report.md.

Usage:
  python merge_review.py --math-dir work/<slug>/math --results-dir math/reviews [--strict]
"""
from __future__ import annotations

import argparse
import glob
import json
import sys
from pathlib import Path

VERDICTS = {"ok", "fix", "reject", "open"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--math-dir", required=True)
    ap.add_argument("--results-dir", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()
    math = Path(args.math_dir)
    rdir = Path(args.results_dir) if args.results_dir else math / "reviews"
    out = Path(args.out) if args.out else math / "reviewed_map.json"

    inv_doc = json.loads((math / "inventory.json").read_text(encoding="utf-8"))
    inv = {e["id"]: e for e in inv_doc["entries"]}
    base_path = math / "map.json"
    base = json.loads(base_path.read_text(encoding="utf-8")) if base_path.exists() else {}

    results = {}
    for rf in sorted(glob.glob(str(rdir / "result_*.json"))):
        try:
            data = json.loads(Path(rf).read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            print(f"ERROR parse {rf}: {exc}", file=sys.stderr)
            return 2
        for k, v in data.items():
            kk = k
            if kk not in inv:
                for cand in (kk + ".png", Path(kk).name, Path(kk).name + ".png"):
                    if cand in inv:
                        kk = cand
                        break
            results.setdefault(kk, v)

    missing = sorted(set(inv) - set(results))
    unknown = sorted(set(results) - set(inv))
    invalid = []
    fix_missing = []
    reviewed = {}
    counts = {"ok": 0, "fix": 0, "reject": 0, "open": 0}
    for k in sorted(inv):
        b = base.get(k, {})
        r = results.get(k)
        if r is None:
            continue
        verdict = (r.get("verdict") or "").strip().lower()
        if verdict not in VERDICTS:
            invalid.append((k, verdict))
            continue
        if verdict == "fix" and not (r.get("corrected_tex") or "").strip():
            fix_missing.append(k)
            continue
        counts[verdict] += 1
        tex = (r.get("corrected_tex") or "").strip() if verdict == "fix" else (b.get("tex") or "").strip()
        kind = (r.get("kind") or b.get("kind") or "").strip()
        entry = {
            "image": inv[k]["image"],
            "tex": tex,
            "kind": kind,
            "confidence": r.get("confidence") or b.get("confidence") or "",
            "review_status": verdict,
            "review_issues": r.get("issues") or [],
            "review_evidence": r.get("evidence") or "",
            "notes": b.get("notes") or "",
        }
        if verdict in ("reject", "open"):
            entry["needs_rewrite"] = True
        reviewed[k] = entry

    out.write_text(json.dumps(reviewed, indent=1, ensure_ascii=False), encoding="utf-8")

    lines = ["# Formula review report", "",
             f"- formulas in inventory: {len(inv)}",
             f"- reviewed: {len(reviewed)}",
             f"- ok: {counts['ok']}  fix: {counts['fix']}  reject: {counts['reject']}  open: {counts['open']}",
             f"- missing review: {len(missing)}  unknown: {len(unknown)}  "
             f"invalid: {len(invalid)}  fix-missing-tex: {len(fix_missing)}", ""]
    if missing:
        lines += ["## Missing review", ""] + [f"- `{x}`" for x in missing[:200]] + [""]
    if unknown:
        lines += ["## Unknown ids", ""] + [f"- `{x}`" for x in unknown[:100]] + [""]
    if invalid:
        lines += ["## Invalid verdicts", ""] + [f"- `{x}`: {v!r}" for x, v in invalid[:100]] + [""]
    if fix_missing:
        lines += ["## fix without corrected_tex", ""] + [f"- `{x}`" for x in fix_missing[:100]] + [""]
    changed = [(k, v) for k, v in reviewed.items() if v["review_status"] == "fix"]
    if changed:
        lines += ["## Corrected formulas", "", "| id | kind | issues | corrected_tex |", "|---|---|---|---|"]
        for k, v in changed[:300]:
            issues = "; ".join(str(x) for x in (v.get("review_issues") or []))[:160]
            tex = (v.get("tex") or "").replace("|", r"\|").replace("\n", " ")[:240]
            lines.append(f"| `{k}` | {v['kind']} | {issues} | `{tex}` |")
        lines.append("")
    unresolved = [(k, v) for k, v in reviewed.items() if v["review_status"] in ("reject", "open")]
    if unresolved:
        lines += ["## Unresolved (reject/open)", "", "| id | verdict | issues | evidence |", "|---|---|---|---|"]
        for k, v in unresolved[:300]:
            issues = "; ".join(str(x) for x in (v.get("review_issues") or []))[:200]
            ev = (v.get("review_evidence") or "")[:200]
            lines.append(f"| `{k}` | {v['review_status']} | {issues} | {ev} |")
        lines.append("")
    report = math / "review_report.md"
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"reviewed: {len(reviewed)}/{len(inv)}  {counts}  missing={len(missing)}  "
          f"unknown={len(unknown)}  invalid={len(invalid)}  fix_missing={len(fix_missing)}")
    print(f"wrote {out}")
    print(f"wrote {report}")
    if args.strict and (missing or unknown or invalid or fix_missing or unresolved):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
