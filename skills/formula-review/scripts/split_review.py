#!/usr/bin/env python3
"""Split formula review work into batch task files.

Usage:
  python split_review.py --math-dir work/<slug>/math --batch-size 12
  python split_review.py --math-dir ... --filter open
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path


def load_inventory(path: Path) -> dict:
    """Normalize inventory.json: new {entries:[{id,...}]} or legacy list from math_inventory.py."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    raw = doc.get("entries") if isinstance(doc, dict) else doc
    inv = {}
    for e in raw or []:
        e = dict(e)
        if "id" not in e:
            img = e.get("image") or e.get("file") or ""
            e["id"] = Path(img).name
        if "image" not in e:
            e["image"] = Path(e.get("file") or e["id"]).name
        if "kind_hint" not in e:
            e["kind_hint"] = e.get("kind") or "inline"
        if "occurrences" not in e:
            e["occurrences"] = e.get("contexts") or []
        inv[e["id"]] = e
    return inv


def is_open_or_low(e: dict) -> bool:
    kind = (e.get("kind") or "").strip()
    conf = (e.get("confidence") or "").strip().lower()
    return kind in ("open", "skip") or conf in ("low", "medium") or not (e.get("tex") or "").strip()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--math-dir", required=True)
    ap.add_argument("--batch-size", type=int, default=12)
    ap.add_argument("--filter", choices=["all", "open", "low"], default="all")
    args = ap.parse_args()
    math = Path(args.math_dir)
    inv = load_inventory(math / "inventory.json")
    map_path = math / "map.json"
    m = json.loads(map_path.read_text(encoding="utf-8")) if map_path.exists() else {}

    entries = []
    for k in sorted(inv):
        cand = m.get(k, {})
        item = {
            "id": k,
            "image": inv[k]["image"],
            "image_path": f"images/{inv[k]['image']}",
            "width": inv[k].get("width", 0),
            "height": inv[k].get("height", 0),
            "kind_hint": inv[k].get("kind_hint", "inline"),
            "candidate_tex": cand.get("tex", ""),
            "candidate_kind": cand.get("kind", ""),
            "candidate_confidence": cand.get("confidence", ""),
            "candidate_notes": cand.get("notes", ""),
            "occurrences": inv[k].get("occurrences", [])[:3],
        }
        if args.filter == "open" and not is_open_or_low(item):
            continue
        if args.filter == "low" and not is_open_or_low(item):
            continue
        entries.append(item)

    tasks_dir = math / "review_tasks"
    tasks_dir.mkdir(parents=True, exist_ok=True)
    for old in list(tasks_dir.glob("task_*.json")) + list(tasks_dir.glob("task_*.md")):
        old.unlink()
    reviews_dir = math / "reviews"
    reviews_dir.mkdir(parents=True, exist_ok=True)
    stale = list(reviews_dir.glob("result_*.json"))
    if stale:
        prev = math / "reviews.prev"
        prev.mkdir(parents=True, exist_ok=True)
        for old in stale:
            shutil.move(str(old), str(prev / old.name))
    bs = max(1, args.batch_size)
    batches = [entries[i:i + bs] for i in range(0, len(entries), bs)]
    index = []
    for bi, batch in enumerate(batches, 1):
        tag = f"{bi:03d}"
        (tasks_dir / f"task_{tag}.json").write_text(
            json.dumps({"task": tag, "count": len(batch), "entries": batch}, indent=1, ensure_ascii=False),
            encoding="utf-8")
        lines = [f"# Formula review task {tag} ({len(batch)} entries)", "",
                 "Output STRICT JSON to `math/reviews/result_%s.json`:" % tag,
                 "`{id: {verdict, corrected_tex, kind, confidence, issues, evidence}}`.", ""]
        for e in batch:
            lines.append(f"## {e['id']}")
            lines.append(f"- image: `{e['image_path']}` ({e['width']}x{e['height']}px, hint={e['kind_hint']})")
            lines.append(f"- candidate kind: `{e['candidate_kind']}` confidence=`{e['candidate_confidence']}`")
            lines.append("- candidate tex:")
            lines.append("```latex")
            lines.append(e["candidate_tex"] or "(empty)")
            lines.append("```")
            if e.get("candidate_notes"):
                lines.append(f"- extractor notes: {e['candidate_notes']}")
            occ = (e.get("occurrences") or [{}])[0]
            if occ:
                lines.append(f"- location: `{occ.get('file')}#{occ.get('id')}` display_hint={occ.get('display_hint')}")
                if occ.get("context"):
                    lines.append(f"- context: {occ.get('context','')[:240]}")
            lines.append("")
        (tasks_dir / f"task_{tag}.md").write_text("\n".join(lines), encoding="utf-8")
        index.append({"task": tag, "count": len(batch), "ids": [e["id"] for e in batch],
                      "task_md": f"review_tasks/task_{tag}.md",
                      "task_json": f"review_tasks/task_{tag}.json"})
    (tasks_dir / "task_index.json").write_text(
        json.dumps({"formulas": len(entries), "filter": args.filter,
                    "batch_size": bs, "tasks": index}, indent=1, ensure_ascii=False),
        encoding="utf-8")
    print(f"review formulas: {len(entries)}  batches: {len(batches)}  batch_size: {bs}  filter: {args.filter}")
    print(f"wrote {tasks_dir/'task_index.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
