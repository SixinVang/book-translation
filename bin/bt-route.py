#!/usr/bin/env python3
"""Format router for book-translation skills.

Resolves the book format (epub / pdf / other) and returns the route for a given
pipeline stage. Authority: conventions/FORMAT_ROUTING.md.

Format detection order:
  1. work/<slug>/state.json  -> format
  2. inputs/<book>.yaml      -> format
  3. work/<slug>/src/book.src.<ext> extension
  4. inputs/<book> extension

Usage:
  bt-route.py [--slug SLUG | --format FMT | --book PATH] [--stage STAGE] [--json]

Stages: pre-translation | translate | refine | review | relayout | deliver
        | formula-extract-rewrite | formula-review | formula-backfill
        | formula-visual-qa | all (default)

Exit code: 0 when the route is supported (implemented / format-agnostic),
           2 when reserved or unsupported.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
WORK = REPO / "work"
INPUTS = REPO / "inputs"

STAGES = [
    "pre-translation", "translate", "refine", "review", "relayout", "deliver",
    "formula-extract-rewrite", "formula-review", "formula-backfill",
    "formula-visual-qa",
]

# stage -> entry point for the EPUB (implemented) path
EPUB_ENTRY = {
    "pre-translation": "skills/pre-translation/epub/SKILL.md",
    "translate": "skills/translate-books-with-llms/epub/SKILL.md",
    "refine": "skills/book-refine/epub/SKILL.md",
    "review": "skills/book-review/epub/SKILL.md",
    "relayout": "skills/latex-relayout/epub/SKILL.md",
    "deliver": "skills/incremental-parallel-book-translation/epub/SKILL.md",
    "formula-extract-rewrite": "skills/formula-extract-rewrite/epub/SKILL.md",
    "formula-review": "skills/formula-review/epub/SKILL.md",
    "formula-backfill": "skills/formula-backfill/epub/SKILL.md",
    "formula-visual-qa": "skills/formula-visual-qa/epub/SKILL.md",
}

# PDF reserved extension points (per conventions/FORMAT_ROUTING.md §3)
PDF_ENTRY = {
    "pre-translation": "skills/pre-translation/pdf/SKILL.md",
    "translate": "skills/translate-books-with-llms/pdf/SKILL.md",
    "refine": "skills/book-refine/pdf/SKILL.md",
    "review": "skills/book-review/pdf/SKILL.md",
    "relayout": "skills/latex-relayout/pdf/SKILL.md",
    "deliver": "skills/incremental-parallel-book-translation/pdf/SKILL.md",
    "formula-extract-rewrite": "skills/formula-extract-rewrite/pdf/SKILL.md",
    "formula-review": "skills/formula-review/pdf/SKILL.md",
    "formula-backfill": "skills/formula-backfill/pdf/SKILL.md",
    "formula-visual-qa": "skills/formula-visual-qa/pdf/SKILL.md",
}

# PDF stages that already work (engine-level or format-agnostic)
PDF_READY_STAGES = {
    "pre-translation": "pdf 元数据/前几页可用 pdftotext 读取，YAML 默认输出 PDF",
    "translate": "引擎 translate.py 已支持 PDF 输入（产出 PDF，--refine 不适用）",
    "formula-review": "与格式无关：只吃 math/inventory.json 与公式位图（需上游先产出）",
    "formula-backfill": "与格式无关：只吃 tex/ 与 math/reviewed_map.json",
    "formula-visual-qa": "与格式无关：只吃构建 PDF 与 tex/",
}

VALID_FORMATS = {"epub", "pdf", "docx", "md", "txt", "srt", "fb2", "mobi", "azw3"}


def detect_format(slug: str | None = None, book: str | None = None,
                  fmt: str | None = None) -> tuple[str, str]:
    """Return (format, source) following the documented detection order."""
    if fmt:
        return fmt.lower().lstrip("."), "--format"
    if not slug:
        slug = os.environ.get("BOOK_SLUG")
    if slug:
        st = WORK / slug / "state.json"
        if st.exists():
            try:
                data = json.loads(st.read_text(encoding="utf-8"))
                if data.get("format"):
                    return str(data["format"]).lower().lstrip("."), "state.json"
            except Exception:  # noqa: BLE001
                pass
        # inputs yaml by slug
        for yml in sorted(INPUTS.glob("*.yaml")):
            try:
                text = yml.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            m_slug = re.search(r"^slug:\s*(.+)$", text, re.M)
            if m_slug and m_slug.group(1).strip().strip('"\'') != slug:
                continue
            m_fmt = re.search(r"^format:\s*(.+)$", text, re.M)
            if m_fmt and (m_slug or yml.name.startswith(slug)):
                return m_fmt.group(1).strip().strip('"\'').lower(), f"inputs/{yml.name}"
        # src copy extension
        src = WORK / slug / "src"
        if src.is_dir():
            for p in sorted(src.glob("book.src.*")):
                ext = p.suffix.lower().lstrip(".")
                if ext:
                    return ext, f"src/{p.name}"
    if book:
        p = Path(book)
        if not p.exists():
            p = INPUTS / book
        if not p.exists():
            return "unknown", f"missing:{book}"
        yml = p.with_name(p.name + ".yaml")
        if yml.exists():
            m = re.search(r"^format:\s*(.+)$", yml.read_text(encoding="utf-8", errors="ignore"), re.M)
            if m:
                return m.group(1).strip().strip('"\'').lower(), f"inputs/{yml.name}"
        return p.suffix.lower().lstrip("."), f"path:{p.name}"
    # single book in inputs/
    skip_names = {"readme.md", "readme.txt", "readme", "license", "license.md"}
    books = [p for p in sorted(INPUTS.iterdir()) if p.is_file()
             and not p.name.startswith(".") and p.name.lower() not in skip_names
             and p.suffix.lower().lstrip(".") in VALID_FORMATS] if INPUTS.is_dir() else []
    if len(books) == 1:
        p = books[0]
        yml = p.with_name(p.name + ".yaml")
        if yml.exists():
            m = re.search(r"^format:\s*(.+)$", yml.read_text(encoding="utf-8", errors="ignore"), re.M)
            if m:
                return m.group(1).strip().strip('"\'').lower(), f"inputs/{yml.name}"
        return p.suffix.lower().lstrip("."), f"inputs/{p.name}"
    return "unknown", "undetected"


def route(format_: str, stage: str) -> dict:
    entry = EPUB_ENTRY.get(stage, "skills/incremental-parallel-book-translation/epub/SKILL.md")
    out = {
        "format": format_,
        "stage": stage,
        "supported": False,
        "route": "unsupported",
        "status": "unsupported",
        "entry": "",
        "extension_point": "conventions/FORMAT_ROUTING.md#3-pdf-预留路径本轮只建路由不实现",
        "reason": f"格式 {format_} 未知或不支持",
    }
    if format_ == "epub":
        out.update({
            "supported": True,
            "route": "epub",
            "status": "implemented",
            "entry": entry,
            "extension_point": "",
            "reason": "epub 端到端已实现",
        })
        return out
    if format_ == "pdf":
        if stage in PDF_READY_STAGES:
            out.update({
                "supported": True,
                "route": "pdf-ready",
                "status": "implemented",
                "entry": PDF_ENTRY.get(stage, entry),
                "extension_point": "",
                "reason": PDF_READY_STAGES[stage],
            })
            return out
        out.update({
            "supported": False,
            "route": "reserved-pdf",
            "status": "reserved",
            "entry": PDF_ENTRY.get(stage, "skills/incremental-parallel-book-translation/pdf/SKILL.md"),
            "reason": f"pdf 端到端未实现（stage={stage}）；保留扩展位，返回 unsupported_format",
        })
        return out
    if format_ in VALID_FORMATS:
        out.update({
            "supported": False,
            "route": "unsupported",
            "status": "unsupported",
            "entry": "",
            "reason": f"格式 {format_} 无端到端支持（预留扩展位，返回 unsupported_format）",
        })
        return out
    return out


def format_human(res: dict) -> str:
    lines = [
        f"format={res['format']} stage={res['stage']} route={res['route']} status={res['status']} "
        f"supported={'yes' if res['supported'] else 'no'}",
        f"entry: {res['entry']}",
        f"reason: {res['reason']}",
    ]
    if res.get("extension_point"):
        lines.append(f"extension_point: {res['extension_point']}")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--slug")
    ap.add_argument("--book")
    ap.add_argument("--format", dest="fmt")
    ap.add_argument("--stage", default="all", choices=STAGES + ["all"])
    ap.add_argument("--json", action="store_true")
    ns = ap.parse_args()

    fmt, src = detect_format(ns.slug, ns.book, ns.fmt)
    stage = ns.stage
    if stage == "all":
        stages = {s: route(fmt, s) for s in STAGES}
        res = {
            "format": fmt,
            "source": src,
            "supported": all(r["supported"] for r in stages.values()),
            "route": "epub" if fmt == "epub" else ("reserved-pdf" if fmt == "pdf" else "unsupported"),
            "stages": stages,
        }
        supported = res["supported"]
    else:
        res = route(fmt, stage)
        res["source"] = src
        supported = res["supported"]

    if ns.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif stage == "all":
        print(f"format={fmt} source={src}")
        for s, r in res["stages"].items():
            print(f"  {s:24} route={r['route']:12} status={r['status']:12} supported={'yes' if r['supported'] else 'no'}")
    else:
        print(format_human(res))
    return 0 if supported else 2


if __name__ == "__main__":
    sys.exit(main())
