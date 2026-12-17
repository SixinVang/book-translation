#!/usr/bin/env python3
"""Inventory formula images in an EPUB and split them into batched tasks.

Usage:
  python extract_inventory.py --epub book.epub --math-dir work/<slug>/math --batch-size 24
  python extract_inventory.py --epub-dir build/epub --math-dir ... --include-all-img

Outputs under --math-dir:
  inventory.json
  images/<image-name>            (extracted bitmaps for subagents to read)
  tasks/task_NNN.json / .md
  tasks/index.json
  sheets/sheet_NNN.png           (contact sheets, if Pillow available)

Formula bitmap detection:
  * <math altimg="...">  (MathML with bitmap fallback) — always formula
  * <img src="..."> inside .informalEquation or filename matching formula regex
  * optionally --include-all-img for every image
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

from lxml import etree

FORMULA_NAME_RE = re.compile(r"(matheq|formula|math|^eq[_-]?\d|eq\d|_eq|equation)", re.I)
IMG_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}


def local(tag) -> str:
    return etree.QName(tag).localname if isinstance(tag, str) else ""


def load_docs(epub: Path | None, epub_dir: Path | None):
    """Yield (name, bytes, image_loader)."""
    if epub and epub.exists():
        z = zipfile.ZipFile(epub)
        names = [n for n in z.namelist() if n.lower().endswith((".xhtml", ".html", ".htm"))]

        def reader(n):
            return z.read(n)

        def exists(n):
            return n in z.namelist()

        def image_bytes(name):
            # try exact, then basename search
            if name in z.namelist():
                return z.read(name)
            base = Path(name).name
            for n in z.namelist():
                if Path(n).name == base:
                    return z.read(n)
            return None

        return [(n, reader(n), image_bytes) for n in sorted(names)], z

    root = epub_dir
    docs = []
    for p in sorted(root.rglob("*")):
        if p.suffix.lower() in (".xhtml", ".html", ".htm"):
            docs.append((str(p.relative_to(root)), p.read_bytes(),
                         lambda name, root=root: read_dir_image(root, name)))
    return docs, None


def read_dir_image(root: Path, name: str):
    p = root / name
    if p.exists():
        return p.read_bytes()
    base = Path(name).name
    for cand in root.rglob(base):
        return cand.read_bytes()
    return None


def context_of(el, doc_root) -> tuple[str, str, bool]:
    """Return (file-relative id, context text, display hint)."""
    eid = None
    in_eq = False
    anc = el
    display = False
    for x in el.iterancestors():
        if isinstance(x.tag, str) and "informalEquation" in (x.get("class") or ""):
            in_eq = True
    if local(el.tag) == "math":
        display = (el.get("display") or "").lower() == "block"
    anc = el.getparent()
    context = ""
    while anc is not None and isinstance(anc.tag, str):
        tag = local(anc.tag)
        if not eid and anc.get("id"):
            eid = anc.get("id")
        if tag in ("p", "li", "td", "th", "figcaption", "div"):
            txt = re.sub(r"\s+", " ", "".join(anc.itertext())).strip()
            if txt:
                context = txt[:300]
                if tag != "div":
                    break
        anc = anc.getparent()
    return eid or "", context, (display or in_eq)


def img_size(data: bytes):
    try:
        from PIL import Image
        from io import BytesIO
        im = Image.open(BytesIO(data))
        return im.size
    except Exception:
        return (0, 0)


def main() -> int:
    ap = argparse.ArgumentParser()
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--epub")
    src.add_argument("--epub-dir")
    ap.add_argument("--math-dir", required=True)
    ap.add_argument("--batch-size", type=int, default=24)
    ap.add_argument("--include-all-img", action="store_true")
    ap.add_argument("--img-regex", default=FORMULA_NAME_RE.pattern)
    args = ap.parse_args()

    math = Path(args.math_dir)
    images_dir = math / "images"
    tasks_dir = math / "tasks"
    sheets_dir = math / "sheets"
    for d in (math, images_dir, tasks_dir, sheets_dir):
        d.mkdir(parents=True, exist_ok=True)

    name_re = re.compile(args.img_regex, re.I)
    docs, zf = load_docs(Path(args.epub) if args.epub else None,
                         Path(args.epub_dir) if args.epub_dir else None)
    entries: dict[str, dict] = {}

    def add_image(src_name: str, data: bytes | None, occurrence: dict, hint: str):
        base = Path(src_name).name
        if not base or Path(base).suffix.lower() not in IMG_EXT:
            return
        sha = hashlib.sha256(data).hexdigest() if data else ""
        key = f"sha:{sha}" if sha else base
        if key not in entries:
            w, h = img_size(data) if data else (0, 0)
            if data:
                (images_dir / base).write_bytes(data)
            entries[key] = {
                "id": base,
                "image": base,
                "image_path": f"images/{base}",
                "sha256": sha,
                "width": w,
                "height": h,
                "kind_hint": hint,
                "occurrences": [],
            }
        entries[key]["occurrences"].append(occurrence)

    for name, raw, image_loader in docs:
        try:
            root = etree.fromstring(raw, etree.XMLParser(recover=True, huge_tree=True))
        except Exception as exc:  # noqa: BLE001
            print(f"warn: parse failed {name}: {exc}", file=sys.stderr)
            continue
        for el in root.iter():
            if not isinstance(el.tag, str):
                continue
            tag = local(el.tag)
            src_name = None
            hint = "inline"
            is_formula = False
            if tag == "math":
                src_name = el.get("altimg") or ""
                hint = "display" if (el.get("display") or "").lower() == "block" else "inline"
                is_formula = bool(src_name)
            elif tag == "img":
                src_name = el.get("src") or ""
                is_formula = bool(src_name) and (
                    args.include_all_img or bool(name_re.search(Path(src_name).name))
                )
                if not is_formula and src_name:
                    for anc in el.iterancestors():
                        if "informalEquation" in (anc.get("class") or ""):
                            is_formula = True
                            break
                hint = "display" if any(
                    "informalEquation" in (anc.get("class") or "")
                    for anc in el.iterancestors()
                ) else "inline"
            if not is_formula or not src_name:
                continue
            base = Path(src_name).name
            data = image_loader(src_name)
            if data is None:
                # try images/<base> inside epub
                data = image_loader(f"images/{base}") or image_loader(f"OPS/images/{base}")
            eid, ctx, disp = context_of(el, root)
            add_image(base, data, {
                "file": name,
                "id": eid,
                "display_hint": bool(disp),
                "context": ctx,
            }, hint)

    # stable order
    ordered = sorted(entries.values(), key=lambda e: e["image"])
    (math / "inventory.json").write_text(
        json.dumps({"count": len(ordered), "entries": ordered}, indent=1, ensure_ascii=False),
        encoding="utf-8")

    # batches
    bs = max(1, args.batch_size)
    batches = [ordered[i:i + bs] for i in range(0, len(ordered), bs)]
    index = []
    try:
        from PIL import Image, ImageDraw, ImageFont
        have_pil = True
    except Exception:
        have_pil = False

    for bi, batch in enumerate(batches, 1):
        tag = f"{bi:03d}"
        ids = [e["id"] for e in batch]
        (tasks_dir / f"task_{tag}.json").write_text(
            json.dumps({"task": tag, "count": len(batch), "entries": batch}, indent=1, ensure_ascii=False),
            encoding="utf-8")
        lines = [f"# Formula task {tag} ({len(batch)} entries)", "",
                 "Read each image and return STRICT JSON in `math/parts/part_%s.json`:" % tag,
                 "`{id: {image, tex, kind, confidence, notes}}`.", ""]
        for e in batch:
            occ = e["occurrences"][0] if e["occurrences"] else {}
            lines.append(f"## {e['id']}")
            lines.append(f"- image: `{e['image_path']}` ({e['width']}x{e['height']}px, hint={e['kind_hint']})")
            if occ:
                lines.append(f"- location: `{occ.get('file')}#{occ.get('id')}` display_hint={occ.get('display_hint')}")
                lines.append(f"- context: {occ.get('context','')[:240]}")
            lines.append("")
        (tasks_dir / f"task_{tag}.md").write_text("\n".join(lines), encoding="utf-8")

        sheet_name = f"sheet_{tag}.png"
        if have_pil:
            cols = 3
            cell_w, cell_h = 420, 220
            rows = (len(batch) + cols - 1) // cols
            sheet = Image.new("RGB", (cols * cell_w, rows * cell_h), (255, 255, 255))
            dr = ImageDraw.Draw(sheet)
            for k, e in enumerate(batch):
                x0, y0 = (k % cols) * cell_w, (k // cols) * cell_h
                dr.rectangle([x0, y0, x0 + cell_w - 1, y0 + cell_h - 1], outline=(200, 200, 200))
                dr.text((x0 + 6, y0 + 4), e["id"], fill=(0, 0, 0))
                p = images_dir / e["image"]
                try:
                    im = Image.open(p).convert("RGBA")
                    bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
                    im = Image.alpha_composite(bg, im).convert("RGB")
                    im.thumbnail((cell_w - 16, cell_h - 30))
                    sheet.paste(im, (x0 + 8, y0 + 24))
                except Exception:
                    pass
            sheet.save(sheets_dir / sheet_name)
        index.append({"task": tag, "count": len(batch), "ids": ids,
                      "task_md": f"tasks/task_{tag}.md",
                      "task_json": f"tasks/task_{tag}.json",
                      "sheet": f"sheets/{sheet_name}" if have_pil else None})

    (tasks_dir / "index.json").write_text(
        json.dumps({"formulas": len(ordered), "batch_size": bs, "tasks": index},
                   indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"formulas: {len(ordered)}  images: {len(ordered)}  batches: {len(batches)}  "
          f"batch_size: {bs}  tasks: {tasks_dir}")
    print(f"wrote {math/'inventory.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
