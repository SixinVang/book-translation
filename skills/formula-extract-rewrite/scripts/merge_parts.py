#!/usr/bin/env python3
"""Merge math/parts/part_*.json into math/map.json and check coverage.

Usage:
  python merge_parts.py --math-dir work/<slug>/math [--strict]

Checks:
  * every inventory id has a part entry (missing)
  * conflicting tex between parts (conflicts)
  * unknown ids not in inventory (unknown)
  * open/skip entries must carry notes (notes)
Exit code 1 when --strict and any missing/conflict/unknown/invalid notes.
"""
from __future__ import annotations

import argparse
import glob
import json
import re
import sys
from pathlib import Path

VALID_KINDS = {"inline", "display", "text", "open", "skip"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--math-dir", required=True)
    ap.add_argument("--parts-dir", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()
    math = Path(args.math_dir)
    parts_dir = Path(args.parts_dir) if args.parts_dir else math / "parts"
    out = Path(args.out) if args.out else math / "map.json"

    inv_doc = json.loads((math / "inventory.json").read_text(encoding="utf-8"))
    inv = {e["id"]: e for e in inv_doc["entries"]}
    merged: dict[str, dict] = {}
    conflicts = []
    unknown = []
    part_files = sorted(glob.glob(str(parts_dir / "part_*.json")))
    for pf in part_files:
        try:
            data = json.loads(Path(pf).read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            print(f"ERROR parse {pf}: {exc}", file=sys.stderr)
            return 2
        for k, v in data.items():
            # tolerate subagents omitting the image extension or path
            kk = k
            if kk not in inv:
                for cand in (kk + ".png", Path(kk).name, Path(kk).name + ".png"):
                    if cand in inv:
                        kk = cand
                        break
            if kk not in inv:
                unknown.append((k, Path(pf).name))
                continue
            k = kk
            v = dict(v or {})
            v.setdefault("image", inv[k]["image"])
            if k in merged and (merged[k].get("tex") or "").strip() != (v.get("tex") or "").strip():
                conflicts.append((k, merged[k].get("tex"), v.get("tex"), Path(pf).name))
            merged[k] = v

    inlimg_left = [k for k, v in merged.items() if "\\inlimg" in ((v.get("tex") or ""))]
    missing = sorted(set(inv) - set(merged))
    invalid_kind = []
    missing_notes = []
    for k, v in merged.items():
        kind = (v.get("kind") or "").strip()
        if kind not in VALID_KINDS:
            invalid_kind.append((k, kind))
        if kind in ("open", "skip") and not (v.get("notes") or "").strip():
            missing_notes.append(k)

    out.write_text(json.dumps(dict(sorted(merged.items())), indent=1, ensure_ascii=False),
                   encoding="utf-8")
    kinds = {}
    for v in merged.values():
        kinds[v.get("kind", "?")] = kinds.get(v.get("kind", "?"), 0) + 1
    print(f"parts: {len(part_files)}  inventory: {len(inv)}  merged: {len(merged)}")
    print(f"missing: {len(missing)}  conflicts: {len(conflicts)}  unknown: {len(unknown)}  "
          f"invalid_kind: {len(invalid_kind)}  missing_notes: {len(missing_notes)}  "
          f"inlimg_left: {len(inlimg_left)}")
    print(f"kinds: {kinds}")
    for x in conflicts[:10]:
        print("  conflict", x)
    for x in missing[:10]:
        print("  missing", x)
    for x in unknown[:10]:
        print("  unknown", x)
    for x in missing_notes[:10]:
        print("  missing notes", x)
    print(f"wrote {out}")
    if args.strict and (missing or conflicts or unknown or invalid_kind or missing_notes or inlimg_left):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
