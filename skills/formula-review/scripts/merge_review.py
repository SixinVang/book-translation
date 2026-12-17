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
    ap.add_argument("--allow-open", action="store_true",
                    help="with --strict: unresolved reject/open entries with evidence do not fail")
    args = ap.parse_args()
    math = Path(args.math_dir)
    rdir = Path(args.results_dir) if args.results_dir else math / "reviews"
    out = Path(args.out) if args.out else math / "reviewed_map.json"

    from split_review import load_inventory
    inv = load_inventory(math / "inventory.json")
    base_path = math / "map.json"
    base = json.loads(base_path.read_text(encoding="utf-8")) if base_path.exists() else {}

    # optional: validate result files against review_tasks/task_index.json (skip stale batches)
    task_ids = {}
    idx_path = math / "review_tasks" / "task_index.json"
    if idx_path.exists():
        try:
            tidx = json.loads(idx_path.read_text(encoding="utf-8"))
            task_ids = {t["task"]: set(t.get("ids") or []) for t in tidx.get("tasks", [])}
        except Exception:  # noqa: BLE001
            task_ids = {}
    stale_results = []
    stale_keys = []

    results = {}
    for rf in sorted(glob.glob(str(rdir / "result_*.json"))):
        try:
            data = json.loads(Path(rf).read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            print(f"ERROR parse {rf}: {exc}", file=sys.stderr)
            return 2
        if task_ids:
            tag = Path(rf).stem.split("_", 1)[-1]
            allowed = task_ids.get(tag)
            if allowed is None:
                stale_results.append(Path(rf).name)
                continue
            stale_keys += [k for k in data if k not in allowed]
        for k, v in data.items():
            kk = k
            if kk not in inv:
                for cand in (kk + ".png", Path(kk).name, Path(kk).name + ".png"):
                    if cand in inv:
                        kk = cand
                        break
            results.setdefault(kk, v)

    if stale_keys:  # keep only keys that belong to this batch
        results = {k: v for k, v in results.items() if k not in set(stale_keys)}
    missing = sorted(set(inv) - set(results))
    unknown = sorted(set(results) - set(inv))
    invalid = []
    fix_missing = []
    reviewed = {}
    counts = {"ok": 0, "fix": 0, "reject": 0, "open": 0}
    kind_counts = {}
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
        kind_counts[entry["kind"] or "(empty)"] = kind_counts.get(entry["kind"] or "(empty)", 0) + 1

    out.write_text(json.dumps(reviewed, indent=1, ensure_ascii=False), encoding="utf-8")

    lines = ["# Formula review report", "",
             f"- formulas in inventory: {len(inv)}",
             f"- batches: {len(glob.glob(str(rdir / 'result_*.json')))} results"
             + (f" (stale skipped: {len(stale_results)})" if stale_results else ""),
             f"- reviewed: {len(reviewed)}",
             f"- ok: {counts['ok']}  fix: {counts['fix']}  reject: {counts['reject']}  open: {counts['open']}",
             f"- kind distribution: {dict(sorted(kind_counts.items()))}",
             f"- missing review: {len(missing)}  unknown: {len(unknown)}  "
             f"invalid: {len(invalid)}  fix-missing-tex: {len(fix_missing)}", ""]
    if stale_results or stale_keys:
        lines += ["## Stale results ignored", ""]
        lines += [f"- stale result file: `{x}`" for x in stale_results[:100]]
        lines += [f"- stale key: `{x}`" for x in sorted(set(stale_keys))[:100]]
        lines += [""]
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
    unresolved_blocking = [] if args.allow_open else unresolved
    if args.strict and (missing or unknown or invalid or fix_missing or unresolved_blocking):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
