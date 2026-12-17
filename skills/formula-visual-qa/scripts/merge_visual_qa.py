#!/usr/bin/env python3
"""Merge read-only visual-QA batch results into a report and issues list.

Inputs:
  <visual-dir>/candidates.json
  <visual-dir>/results/result_NNN.json   (one per batch subagent)

Result schema:
  {"<candidate_id>": {"verdict": "ok|fix|open",
                      "severity": "P1|P2|P3|none",
                      "issues": ["..."],
                      "evidence": "...",
                      "suggested_fix": "..."}}

Usage:
  python merge_visual_qa.py --visual-dir work/<slug>/audit/visual_qa --strict
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--visual-dir", required=True)
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()
    vdir = Path(args.visual_dir)
    cand_file = vdir / "candidates.json"
    if not cand_file.exists():
        print(f"ERROR: missing {cand_file}")
        return 2
    candidates = json.loads(cand_file.read_text(encoding="utf-8"))
    ids = [c["id"] for c in candidates]
    by_id = {c["id"]: c for c in candidates}
    results = {}
    for rp in sorted((vdir / "results").glob("result_*.json")):
        try:
            data = json.loads(rp.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"WARN: cannot parse {rp}: {e}")
            continue
        for k, v in (data or {}).items():
            if k in by_id and isinstance(v, dict):
                results[k] = v

    missing = [i for i in ids if i not in results]
    counts = {"ok": 0, "fix": 0, "open": 0}
    issues = []
    schema_warnings = []
    for cid in ids:
        v = results.get(cid)
        if not v:
            continue
        verdict = str(v.get("verdict") or "open").strip().lower()
        if verdict not in counts:
            verdict = "open"
        counts[verdict] += 1
        if verdict != "ok":
            for field in ("issues", "evidence", "suggested_fix"):
                if not v.get(field):
                    schema_warnings.append((cid, verdict, field))
            c = by_id[cid]
            issues.append({
                "id": cid,
                "verdict": verdict,
                "severity": str(v.get("severity") or ("P1" if verdict == "fix" else "P2")),
                "source": f"{c.get('rel_file')}:{c.get('start_line')}-{c.get('end_line')}",
                "page": c.get("page"),
                "page_image": c.get("page_image"),
                "tag": c.get("tag") or "",
                "issues": v.get("issues") or [],
                "evidence": v.get("evidence") or "",
                "suggested_fix": v.get("suggested_fix") or "",
            })

    (vdir / "issues.json").write_text(
        json.dumps({"total": len(ids), "missing": missing, "counts": counts,
                    "schema_warnings": [list(x) for x in schema_warnings],
                    "issues": issues}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")

    lines = ["# Formula visual-QA report", "",
             f"- candidates: {len(ids)}",
             f"- reviewed: {len(results)}",
             f"- missing: {len(missing)}",
             f"- ok: {counts['ok']}, fix: {counts['fix']}, open: {counts['open']}", ""]
    if missing:
        lines += ["## Missing results", ""]
        for cid in missing:
            c = by_id[cid]
            lines.append(f"- {cid}: `{c.get('rel_file')}:{c.get('start_line')}-{c.get('end_line')}`")
        lines.append("")
    if schema_warnings:
        lines += ["## Schema warnings (fix/open missing required fields)", ""]
        lines += [f"- {cid} ({verdict}): missing `{field}`" for cid, verdict, field in schema_warnings[:200]]
        lines += [""]
    if issues:
        lines += ["## Findings", "",
                  "| id | verdict | severity | source | page | issue | suggested fix |",
                  "|---|---|---|---|---|---|---|"]
        for it in issues:
            iss = "; ".join(str(x) for x in (it["issues"] or []))
            ev = f"{iss} | {it['evidence']}" if it["evidence"] else iss
            ev = ev.replace("|", "\\|").replace("\n", " ")[:300]
            fix = str(it["suggested_fix"]).replace("|", "\\|").replace("\n", " ")[:200]
            lines.append(f"| {it['id']} | {it['verdict']} | {it['severity']} | `{it['source']}` | {it['page'] or '-'} | {ev} | {fix} |")
        lines.append("")
    (vdir / "visual_qa_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"total={len(ids)} reviewed={len(results)} missing={len(missing)} "
          f"ok={counts['ok']} fix={counts['fix']} open={counts['open']} out={vdir / 'visual_qa_report.md'}")

    if args.strict:
        blocking = [it for it in issues if it["verdict"] == "fix" or (
            it["verdict"] == "open" and it["severity"] in ("P1", "P2"))]
        if missing or blocking:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
