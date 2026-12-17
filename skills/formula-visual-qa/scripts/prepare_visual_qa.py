#!/usr/bin/env python3
"""Prepare formula visual-QA candidates, rendered page images and batches.

This is the *coordinator* step of formula-visual-qa: it scans the generated
LaTeX for suspicious display formulas, locates their PDF pages, renders page
PNGs, and writes per-batch task files for read-only visual verifier subagents.

Usage:
  python prepare_visual_qa.py --book-root work/<slug>
  python prepare_visual_qa.py --book-root work/<slug> --tags 13.20,13.21
  python prepare_visual_qa.py --book-root work/<slug> --all --batch-size 12
"""
from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
from pathlib import Path

DISPLAY_RE = re.compile(
    r"\\begin\{(equation\*?|align\*?|gather\*?|multline\*?)\}(.*?)\\end\{\1\}"
    r"|\\\[(.*?)\\\]"
    r"|\\begin\{center\}.*?\\end\{center\}"
    r"|\\begin\{adjustbox\}.*?\\end\{adjustbox\}",
    re.S,
)
TAG_RE = re.compile(r"\\tag\*?\{([^{}]+)\}")
HEADING_RE = re.compile(r"\\bi(?:sec|sub)\{([^{}]*)\}\{([^{}]*)\}\{([^{}]*)\}")
ALIGNED_RE = re.compile(r"\\begin\{aligned\*?\}(.*?)\\end\{aligned\*?\}", re.S)
EQUIV_COMMA_RE = re.compile(r"\\equiv\s*,")
CAP_COMMA_RE = re.compile(r",\s*\\cap\s*\\(?:ldots|cdots)")


def brace_balance(text: str) -> tuple[int, bool]:
    depth = 0
    i = 0
    while i < len(text):
        c = text[i]
        if c == "\\" and i + 1 < len(text):
            nxt = text[i + 1]
            if nxt in "{}" or nxt == "\\":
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


def clean_heading(s: str) -> str:
    s = re.sub(r"\\[A-Za-z]+\*?(?:\[[^\]]*\])?", "", s)
    s = re.sub(r"[{}~]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def read_pdf_pages(pdf: Path) -> list[str]:
    try:
        out = subprocess.run(["pdftotext", "-layout", str(pdf), "-"],
                             capture_output=True, text=True, check=True).stdout
    except Exception as e:
        print(f"WARN: pdftotext failed: {e}", file=sys.stderr)
        return []
    return out.split("\f")


def locate_page(pages: list[str], tag: str, headings: list[tuple[int, str]]) -> int | None:
    # equation tag first: e.g. (13.20)
    if tag:
        t = re.escape(tag.strip())
        pat = re.compile(r"\(\s*" + t + r"\s*\)")
        hits = [i + 1 for i, p in enumerate(pages) if pat.search(p)]
        if hits:
            if len(hits) == 1:
                return hits[0]
            # prefer a hit at/after the section heading page
            hp = locate_heading(pages, headings)
            if hp:
                after = [h for h in hits if h >= hp]
                if after:
                    return after[0]
            return hits[0]
    return locate_heading(pages, headings)


def locate_heading(pages: list[str], headings: list[tuple[int, str]]) -> int | None:
    for _, title in headings:
        t = clean_heading(title)
        if len(t) < 3:
            continue
        # compare with whitespace-flexible plain text
        words = [re.escape(w) for w in t.split() if w]
        if not words:
            continue
        pat = re.compile(r"\\s*".join(words))
        hits = [i + 1 for i, page in enumerate(pages) if pat.search(page)]
        if hits:
            # skip TOC/front-matter hits (typically first ~20 pages) when possible
            body_hits = [h for h in hits if h > 20]
            return body_hits[0] if body_hits else hits[0]
    return None


def in_list_context(text: str, pos: int) -> bool:
    pre = text[:pos]
    # rough nesting check for enumerate/itemize
    depth = 0
    for m in re.finditer(r"\\begin\{(enumerate|itemize)\}|\\end\{(enumerate|itemize)\}", pre):
        if m.group(1):
            depth += 1
        else:
            depth = max(0, depth - 1)
    return depth > 0


def scan_candidates(tex_dir: Path, force_tags: set[str], include_all: bool) -> list[dict]:
    out = []
    files = [q for q in sorted(tex_dir.rglob("*.tex"))
             if "tex.baseline" not in q.parts and q.name not in
             {"preamble.tex", "preamble_resolved.tex", "book.tex", "sample.tex"}]
    for p in files:
        text = p.read_text(encoding="utf-8")
        headings: list[tuple[int, str]] = []
        for hm in HEADING_RE.finditer(text):
            # keep both zh and en title candidates; zh first for page search
            num, en, zh = hm.group(1).strip(), hm.group(2).strip(), hm.group(3).strip()
            if zh:
                headings.append((hm.start(), zh))
            if en:
                headings.append((hm.start(), en))
        for m in DISPLAY_RE.finditer(text):
            body = m.group(2) if m.group(2) is not None else (m.group(3) or "")
            start_line = text[:m.start()].count("\n") + 1
            end_line = text[:m.end()].count("\n") + 1
            tag = ""
            tm = TAG_RE.search(m.group(0))
            if tm:
                tag = tm.group(1).strip()
            reasons = []
            if tag and tag in force_tags:
                reasons.append("manual_tag")
            if include_all:
                reasons.append("all")
            if "\\begin{aligned" in body or "\\\\" in body:
                reasons.append("multiline")
            if any(len(line) > 110 for line in m.group(0).splitlines()) or len(body) > 420:
                reasons.append("long")
            if any(r.strip().startswith("&&") for am in ALIGNED_RE.finditer(body)
                   for r in am.group(1).split("\\\\")):
                reasons.append("lint:right_align")
            if EQUIV_COMMA_RE.search(body):
                reasons.append("lint:equiv_comma")
            if CAP_COMMA_RE.search(body):
                reasons.append("lint:cap_comma")
            depth, neg = brace_balance(m.group(0))
            if neg or depth != 0:
                reasons.append("lint:unbalanced_brace")
            if in_list_context(text, m.start()) and (tag or "multiline" in reasons or "long" in reasons):
                reasons.append("in_list")
            if not reasons:
                continue
            # headings active at this position
            active = [h for h in headings if h[0] < m.start()]
            active_titles = [h[1] for h in active[-4:]]
            # nearest heading titles (last 2, zh/en); used only for page fallback
            nearest = active_titles[-2:] if active_titles else []
            out.append({
                "file": str(p),
                "rel_file": str(p.relative_to(tex_dir.parent)),
                "start_line": start_line,
                "end_line": end_line,
                "tag": tag,
                "reasons": reasons,
                "headings": nearest,
                "tex": m.group(0),
            })
    # stable order; manual/lint/multiline before in_list-only
    def rank(c):
        r = set(c["reasons"])
        priority = 0
        if "manual_tag" in r:
            priority -= 10
        for k in ("lint:right_align", "lint:equiv_comma", "lint:cap_comma", "lint:unbalanced_brace", "multiline", "long"):
            if k in r:
                priority -= 2
        if "in_list" in r:
            priority += 1
        return (priority, c["rel_file"], c["start_line"])
    out.sort(key=rank)
    return out


def render_pages(pdf: Path, candidates: list[dict], pages_dir: Path, dpi: int) -> None:
    pages_dir.mkdir(parents=True, exist_ok=True)
    for c in candidates:
        pno = c.get("page")
        if not pno:
            continue
        dst = pages_dir / f"page_{pno:04d}.png"
        if dst.exists():
            c["page_image"] = str(dst)
            continue
        try:
            subprocess.run(
                ["pdftoppm", "-f", str(pno), "-l", str(pno), "-r", str(dpi),
                 "-png", "-singlefile", str(pdf), str(pages_dir / f"page_{pno:04d}")],
                check=True, capture_output=True, timeout=120,
            )
        except Exception as e:
            print(f"WARN: render page {pno} failed: {e}", file=sys.stderr)
            continue
        if dst.exists():
            c["page_image"] = str(dst)


def make_sheet(images: list[str], dst: Path) -> bool:
    try:
        from PIL import Image
    except Exception:
        return False
    imgs = []
    for p in images:
        try:
            imgs.append(Image.open(p).convert("RGB"))
        except Exception:
            continue
    if not imgs:
        return False
    width = 900
    resized = []
    for im in imgs:
        h = max(1, int(im.height * width / im.width))
        resized.append(im.resize((width, h)))
    cols = 2 if len(resized) > 1 else 1
    rows = math.ceil(len(resized) / cols)
    row_h = [0] * rows
    for i, im in enumerate(resized):
        r = i // cols
        row_h[r] = max(row_h[r], im.height)
    sheet = Image.new("RGB", (width * cols, sum(row_h)), "white")
    y = 0
    for r in range(rows):
        for col in range(cols):
            i = r * cols + col
            if i >= len(resized):
                continue
            sheet.paste(resized[i], (col * width, y))
        y += row_h[r]
    dst.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(dst)
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--book-root", default=None, help="work/<slug> (default $BOOK_ROOT or cwd)")
    ap.add_argument("--pdf", default=None)
    ap.add_argument("--tex-dir", default=None)
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--batch-size", type=int, default=16)
    ap.add_argument("--max-candidates", type=int, default=240)
    ap.add_argument("--tags", default="", help="comma-separated equation tags to force include, e.g. 13.20,13.21")
    ap.add_argument("--all", action="store_true", help="include all display formulas, not only suspicious ones")
    ap.add_argument("--dpi", type=int, default=110)
    ap.add_argument("--no-render", action="store_true")
    args = ap.parse_args()

    root = Path(args.book_root or __import__("os").environ.get("BOOK_ROOT") or ".").resolve()
    pdf = Path(args.pdf).resolve() if args.pdf else root / "out" / "book.pdf"
    tex_dir = Path(args.tex_dir).resolve() if args.tex_dir else root / "tex"
    out_dir = Path(args.out_dir).resolve() if args.out_dir else root / "audit" / "visual_qa"
    if not tex_dir.exists():
        print(f"ERROR: tex dir not found: {tex_dir}", file=sys.stderr)
        return 2
    out_dir.mkdir(parents=True, exist_ok=True)
    # clear stale per-run task/result files so old verdicts never attach to new candidate ids
    for sub in ("tasks", "results"):
        d = out_dir / sub
        if d.is_dir():
            for old in list(d.glob("task_*.json")) + list(d.glob("task_*.md")) + list(d.glob("result_*.json")):
                old.unlink()
        else:
            d.mkdir(parents=True, exist_ok=True)
    pages_dir = out_dir / "pages"
    sheets_dir = out_dir / "batches"

    force_tags = {t.strip() for t in args.tags.split(",") if t.strip()}
    candidates = scan_candidates(tex_dir, force_tags, args.all)
    truncated = False
    if len(candidates) > args.max_candidates:
        candidates = candidates[:args.max_candidates]
        truncated = True

    pages = read_pdf_pages(pdf) if pdf.exists() else []
    if not pdf.exists():
        print(f"WARN: PDF not found: {pdf}", file=sys.stderr)
    for i, c in enumerate(candidates, 1):
        c["id"] = f"C{i:04d}"
        c["page"] = locate_page(pages, c.get("tag", ""), [(-1, h) for h in c.get("headings", [])]) if pages else None
    if not args.no_render and pdf.exists():
        render_pages(pdf, candidates, pages_dir, args.dpi)

    # write candidates.json
    for c in candidates:
        try:
            c["file"] = str(Path(c["file"]).relative_to(root))
        except Exception:
            pass
    (out_dir / "candidates.json").write_text(json.dumps(candidates, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # candidates.md
    md = ["# Formula visual-QA candidates", "",
          f"- book root: `{root}`",
          f"- tex dir: `{tex_dir}`",
          f"- pdf: `{pdf}`" + ("" if pdf.exists() else " (missing)"),
          f"- candidates: {len(candidates)}" + (" (truncated by --max-candidates)" if truncated else ""),
          f"- force tags: {', '.join(sorted(force_tags)) or '-'}", ""]
    if candidates:
        md += ["| id | file:lines | page | reasons | tag |", "|---|---|---|---|---|"]
        for c in candidates:
            loc = f"`{c['rel_file']}:{c['start_line']}-{c['end_line']}`"
            md.append(f"| {c['id']} | {loc} | {c.get('page') or '-'} | {', '.join(c['reasons'])} | {c.get('tag') or '-'} |")
        md.append("")
    (out_dir / "candidates.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    # batch task files
    batch_size = max(1, args.batch_size)
    batches = [candidates[i:i + batch_size] for i in range(0, len(candidates), batch_size)]
    index = {"root": str(root), "pdf": str(pdf), "out_dir": str(out_dir),
             "total_candidates": len(candidates), "batch_size": batch_size,
             "batches": []}
    for bi, batch in enumerate(batches, 1):
        task_id = f"task_{bi:03d}"
        images = [c["page_image"] for c in batch if c.get("page_image") and Path(c["page_image"]).exists()]
        sheet = sheets_dir / f"sheet_{bi:03d}.png"
        sheet_ok = make_sheet(images, sheet) if images else False
        lines = [f"# Formula visual-QA task {bi:03d}", "",
                 f"- BOOK_ROOT: `{root}`",
                 f"- PDF: `{pdf}`",
                 f"- candidates in batch: {len(batch)}",
                 f"- contact sheet: `{sheet}`" if sheet_ok else "- contact sheet: none", ""]
        for c in batch:
            lines += [f"## {c['id']}", "",
                      f"- source: `{c['rel_file']}:{c['start_line']}-{c['end_line']}`",
                      f"- reasons: {', '.join(c['reasons'])}",
                      f"- equation tag: {c.get('tag') or '-'}",
                      f"- rendered page: `{c.get('page_image') or 'PAGE_NOT_FOUND'}` (page {c.get('page') or '?'})",
                      "", "Formula TeX:", "```latex", c["tex"].strip(), "```", ""]
            # context snippet ±8 lines
            try:
                src = (root / c["rel_file"]).read_text(encoding="utf-8").splitlines()
                lo = max(0, c["start_line"] - 9)
                hi = min(len(src), c["end_line"] + 8)
                lines += ["Context:", "```latex", "\n".join(src[lo:hi]), "```", ""]
            except Exception:
                pass
        (out_dir / "tasks" / f"{task_id}.md").write_text("\n".join(lines), encoding="utf-8")
        (out_dir / "tasks" / f"{task_id}.json").write_text(
            json.dumps({"task_id": task_id, "sheet": str(sheet) if sheet_ok else None,
                        "candidates": batch}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        index["batches"].append({"task_id": task_id, "count": len(batch),
                                 "ids": [c["id"] for c in batch],
                                 "sheet": str(sheet) if sheet_ok else None})
    (out_dir / "tasks" / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"candidates={len(candidates)} batches={len(batches)} out={out_dir} pdf={'yes' if pdf.exists() else 'no'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
