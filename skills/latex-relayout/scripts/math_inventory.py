#!/usr/bin/env python3
"""Inventory the math images of an unpacked EPUB and build contact sheets for
vision transcription (image -> LaTeX).

    python src/math_inventory.py inventory   # math/inventory.json
    python src/math_inventory.py sheets      # math/sheets/sheet_*.png
    python src/math_inventory.py apply       # rewrite tex using math/map.json
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

from lxml import etree
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "build" / "epub" / "OEBPS" / "Text"
IMG = ROOT / "images"
MATH = ROOT / "math"
TEX = ROOT / "tex"
SIZES = json.loads((IMG / "sizes.json").read_text()) if (IMG / "sizes.json").exists() else {}


def flatten(path: Path) -> Image.Image:
    im = Image.open(path).convert("RGBA")
    bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
    return Image.alpha_composite(bg, im).convert("RGB")


def inventory() -> dict:
    occ = {}
    for f in sorted(SRC.glob("*.xhtml")):
        tree = etree.parse(str(f), etree.XMLParser(recover=True, huge_tree=True))
        for el in tree.iter():
            if not isinstance(el.tag, str):
                continue
            if etree.QName(el).localname != "img":
                continue
            name = Path(el.get("src") or "").name
            if not name:
                continue
            # context: nearest paragraph-ish ancestor text, plus figure flag
            anc = el.getparent()
            in_figure = False
            context = ""
            while anc is not None and isinstance(anc.tag, str):
                tag = etree.QName(anc).localname
                if tag == "figure":
                    in_figure = True
                if tag in ("p", "li", "td", "figcaption"):
                    context = re.sub(r"\s+", " ", "".join(anc.itertext())).strip()
                    break
                anc = anc.getparent()
            w, h = SIZES.get(name, [0, 0])
            rec = occ.setdefault(name, {"file": name, "w": w, "h": h, "n": 0,
                                        "figure": False, "contexts": []})
            rec["n"] += 1
            rec["figure"] = rec["figure"] or in_figure
            if context and len(rec["contexts"]) < 3:
                rec["contexts"].append(context[:240])
    # classify
    for rec in occ.values():
        if rec["figure"]:
            rec["kind"] = "figure"
        elif rec["h"] >= 46 or rec["w"] >= 260:
            rec["kind"] = "display"
        else:
            rec["kind"] = "inline"
        p = IMG / rec["file"]
        rec["md5"] = hashlib.md5(p.read_bytes()).hexdigest() if p.exists() else ""
    MATH.mkdir(exist_ok=True)
    (MATH / "inventory.json").write_text(json.dumps(list(occ.values()), indent=1, ensure_ascii=False))
    counts = {}
    for r in occ.values():
        counts[r["kind"]] = counts.get(r["kind"], 0) + 1
    print("unique images:", len(occ), counts)
    return occ


def sheets(per_sheet: int = 20, cols: int = 2, tile_w: int = 620, scale: int = 4) -> None:
    """Contact sheets: `cols` columns, `per_sheet` images, labelled with file name."""
    inv = json.loads((MATH / "inventory.json").read_text())
    todo = [r for r in inv if r["kind"] in ("inline", "display")]
    todo.sort(key=lambda r: (r["kind"] != "inline", r["file"]))
    out = MATH / "sheets"
    out.mkdir(exist_ok=True)
    for f in out.glob("sheet_*.png"):
        f.unlink()
    try:
        from PIL import ImageFont
        font = ImageFont.truetype("/System/Library/Fonts/Menlo.ttc", 20)
    except Exception:
        font = ImageFont.load_default()
    for i in range(0, len(todo), per_sheet):
        chunk = todo[i:i + per_sheet]
        rows = (len(chunk) + cols - 1) // cols
        tiles = []
        for r in chunk:
            im = flatten(IMG / r["file"])
            k = max(1, min(scale, tile_w // max(1, im.width)))
            im = im.resize((im.width * k, im.height * k), Image.LANCZOS)
            if im.width > tile_w:
                im = im.resize((tile_w, int(im.height * tile_w / im.width)), Image.LANCZOS)
            tiles.append((r, im))
        row_h = max(im.height for _, im in tiles) + 34
        canvas = Image.new("RGB", (cols * (tile_w + 24) + 12, rows * row_h + 12), "white")
        d = ImageDraw.Draw(canvas)
        for idx, (r, im) in enumerate(tiles):
            cx = 12 + (idx % cols) * (tile_w + 24)
            cy = 12 + (idx // cols) * row_h
            canvas.paste(im, (cx, cy))
            d.text((cx, cy + im.height + 6), f"{i + idx:04d} {r['file']} [{r['kind']}]",
                   fill=(90, 90, 90), font=font)
        canvas.save(out / f"sheet_{i // per_sheet:03d}.png")
    print("sheets:", len(list(out.glob('sheet_*.png'))))


def apply_map() -> None:
    """Replace \\inlimg{...}{file} with real math using math/map.json."""
    mpath = MATH / "map.json"
    if not mpath.exists():
        print("no math/map.json")
        return
    mapping = json.loads(mpath.read_text())
    pat = re.compile(r"\\inlimg\{[0-9.]+(?:pt)?\}\{([^}]+)\}")
    changed = 0
    left = 0
    alone = re.compile(r"\\begin\{(zh|en)block\}\s*\\inlimg\{[0-9.]+(?:pt)?\}\{([^}]+)\}\s*\\end\{\1block\}")
    files = sorted(TEX.glob("ch*/*.tex")) + [p for p in (TEX / "sample.tex",) if p.exists()]
    for f in files:
        s = f.read_text()
        def repl(m):
            nonlocal changed, left
            name = m.group(1)
            ent = mapping.get(name)
            if not ent or not ent.get("tex"):
                left += 1
                return "%% OPEN(math): %s — not transcribed\n" % name + m.group(0)
            changed += 1
            tex = ent["tex"]
            if ent.get("kind") == "text":
                return tex
            if ent.get("kind") == "display" or len(tex) > 60:
                return ("\n\\begin{center}\\begin{adjustbox}{max width=\\linewidth}"
                        "$\\displaystyle %s$\\end{adjustbox}\\end{center}\n" % tex)
            return "$%s$" % tex
        def repl_alone(m):
            nonlocal changed
            ent = mapping.get(m.group(2))
            if not ent or not ent.get("tex"):
                return m.group(0)
            changed += 1
            return ("\n\\begin{center}\\begin{adjustbox}{max width=\\linewidth}"
                    "$\\displaystyle %s$\\end{adjustbox}\\end{center}\n" % ent["tex"])
        new = alone.sub(repl_alone, s)
        new = pat.sub(repl, new)
        if new != s:
            f.write_text(new)
    print(f"replaced {changed}, still bitmap {left}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "inventory"
    {"inventory": inventory, "sheets": lambda: sheets(), "apply": apply_map}.get(cmd, inventory)()
