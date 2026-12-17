#!/usr/bin/env python3
"""Dump one plain-text source slice per section (slices/chNN/secMM.md).

The slice is the EPUB source of that section rendered as readable text with
numbered pair indices, in reading order. Section subagents compare their
rewritten LaTeX against it, so nothing may be dropped.

Usage:
  python3 src/make_slices.py          # write slices for all 27 chapters
  python3 src/make_slices.py 3 4      # only ch03/sec04
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import epub2tex as E  # noqa: E402

SRC = ROOT / "build" / "epub" / "OEBPS" / "Text"
SLICES = ROOT / "slices"

HEAD_TAGS = E.HEAD_TAGS


def txt(el) -> str:
    if el is None:
        return ""
    return E.ws_clean("".join(el.itertext()))


def cell_text(td) -> str:
    """A table cell: prefer the bilingual <div> pair inside it."""
    zhs, ens = [], []
    for d in td.iter():
        if not isinstance(d.tag, str):
            continue
        if E.is_orig(d):
            ens.append(txt(d))
        elif E.is_trans(d):
            zhs.append(txt(d))
    if zhs or ens:
        return " / ".join(x for x in (zhs[0] if zhs else "", ens[0] if ens else "") if x)
    return txt(td)


def own_text(el) -> str:
    """Text of el excluding nested lists (which are rendered separately)."""
    parts = [el.text or ""]
    for ch in E.kids(el):
        if ch.tag in ("ul", "ol"):
            continue
        parts.append(own_text(ch))
        parts.append(ch.tail or "")
    return E.ws_clean("".join(parts))


def render_list(el, depth, out):
    ind = "  " * depth
    items = [li for li in E.kids(el) if li.tag == "li"]
    origs = [li for li in items if E.is_orig(li)]
    trans = [li for li in items if E.is_trans(li)]
    if origs and trans and len(origs) == len(trans):
        pairs = list(zip(origs, trans))
    else:
        pairs = [(li, None) if E.is_orig(li) else (None, li) for li in items]
    n = 0
    for o, t in pairs:
        n += 1
        marker = f"{n}." if el.tag == "ol" else "-"
        z = own_text(t) if t is not None else ""
        e = own_text(o) if o is not None else ""
        out.append(f"{ind}{marker} zh: {z}")
        if e and e != z:
            out.append(f"{ind}   en: {e}")
        for li in (o, t):
            if li is None:
                continue
            for ch in E.kids(li):
                if ch.tag in ("ul", "ol"):
                    render_list(ch, depth + 2, out)


def render(el, depth=0, out=None, idx=None) -> list[str]:
    out = [] if out is None else out
    ind = "  " * depth
    tag = el.tag if isinstance(el.tag, str) else ""
    c = E.cls(el)

    if tag in HEAD_TAGS:
        level = "#" * (2 + depth)
        out.append(f"{ind}{level} {txt(el)}")
        return out
    if tag == "p":
        s = txt(el)
        if s:
            out.append(f"{ind}{s}")
        return out
    if tag in ("ul", "ol"):
        render_list(el, depth, out)
        return out
    if tag == "table":
        rows = [r for r in el.iter() if isinstance(r.tag, str) and r.tag == "tr"]
        head = "th" if rows and any(t.tag == "th" for t in E.kids(rows[0])) else "td"
        ncol = max((len([x for x in E.kids(r) if x.tag in ("td", "th")]) for r in rows), default=0)
        out.append(f"{ind}TABLE {len(rows)} rows x {ncol} cols")
        for r in rows:
            cells = [cell_text(x) for x in E.kids(r) if x.tag in ("td", "th")]
            out.append(f"{ind}  | " + " | ".join(cells) + " |")
        return out
    if tag == "figure":
        img = el.find(".//img")
        cap = ""
        for f in el.iter():
            if isinstance(f.tag, str) and f.tag == "figcaption":
                cap = txt(f)
        alt = (img.get("alt") or "").strip() if img is not None else ""
        name = (img.get("src") or "").split("/")[-1] if img is not None else ""
        out.append(f"{ind}FIGURE {name}  caption: {cap or alt}")
        return out
    if tag == "pre":
        out.append(f"{ind}CODE:")
        for line in "".join(el.itertext()).splitlines():
            out.append(f"{ind}  {line}")
        return out
    if tag in ("div", "section", "blockquote", "nav"):
        kids = E.kids(el)
        real = [k for k in kids if k.tag in HEAD_TAGS or (k.tag in ("p", "ul", "ol", "table", "figure", "pre"))]
        if real and all(k.tag in HEAD_TAGS for k in real) and not own_text(el).replace(txt(real[0]), "").strip():
            for k in real:
                render(k, depth, out)
            return out
        kind = ""
        for k in ("note", "packt_tip", "tip", "warning", "example"):
            if any(k in x for x in c):
                kind = f" {k.upper()}"
        out.append(f"{ind}DIV{kind}")
        for ch in kids:
            render(ch, depth + 1, out)
        return out
    # fallback: emit the text
    s = txt(el)
    if s:
        out.append(f"{ind}{s}")
    return out


def section_slice(units, title=None) -> str:
    lines = []
    if title:
        lines.append(f"# {title}")
        lines.append("")
    n = 0
    for u in units:
        if u[0] == "pair":
            n += 1
            o = E.unwrap(u[1])
            t = E.unwrap(u[2])
            lines.append(f"[{n}] zh:")
            lines.extend(render(t, 1, [], n))
            lines.append(f"[{n}] en:")
            lines.extend(render(o, 1, [], n))
            lines.append("")
        else:
            n += 1
            el = u[1]
            lines.append(f"[{n}] node:")
            lines.extend(render(el, 1, [], n))
            lines.append("")
    return "\n".join(lines) + "\n"


MATH_MAP = {}


def annotate_math(el):
    """Put the transcribed LaTeX of every formula bitmap into the text flow.

    Slices are read-only references, and a worker cannot see an <img>; without
    this annotation a formula that the draft dropped is invisible in the slice
    and the loss looks like a legitimate rewrite.
    """
    for img in list(el.iter()):
        if not isinstance(img.tag, str) or img.tag != "img":
            continue
        name = (img.get("src") or "").split("/")[-1]
        tex = (MATH_MAP.get(name) or {}).get("tex")
        if not tex:
            continue
        kind = (MATH_MAP.get(name) or {}).get("kind")
        mark = "⟦math⟧" if kind == "text" else ("⟦display⟧" if kind == "display" else "⟦")
        tail = img.tail or ""
        img.tail = (mark + tex + ("⟧" if kind != "text" else "")) + tail


def main():
    global MATH_MAP
    rm = ROOT / "math" / "reviewed_map.json"
    mpath = rm if rm.exists() else ROOT / "math" / "map.json"
    MATH_MAP = json.loads(mpath.read_text()) if mpath.exists() else {}
    args = sys.argv[1:]
    only = None
    if len(args) == 2:
        only = (int(args[0]), int(args[1]))
    written = []
    chapters = sorted(
        (int(m.group(1)), p) for p in SRC.glob("Chapter_*.xhtml")
        if (m := re.match(r"Chapter_(\d+)\.xhtml$", p.name))
    )
    if not chapters:
        chapters = [(i, SRC / f"Chapter_{i}.xhtml") for i in range(1, 28)]
    for i, chap_path in chapters:
        if only and only[0] != i:
            continue
        doc = E.Doc(chap_path)
        annotate_math(doc.body)
        (num, en, zh), rest = E.chapter_meta(doc)
        cdir = SLICES / f"ch{i:02d}"
        cdir.mkdir(parents=True, exist_ok=True)
        if E.whole_block_chapter(doc):
            o_el, t_el = E.unwrap(doc.units[0][1]), E.unwrap(doc.units[0][2])
            o_parts = E.split_whole_side(o_el)
            t_parts = E.split_whole_side(t_el)
            for j in range(max(len(o_parts), len(t_parts))):
                h_o, nodes_o = o_parts[j] if j < len(o_parts) else (None, [])
                h_t, nodes_t = t_parts[j] if j < len(t_parts) else (None, [])
                title = txt(h_t) or txt(h_o)
                units = []
                for a, b in zip(nodes_o, nodes_t):
                    units.append(("pair", a, b))
                if len(nodes_o) != len(nodes_t):
                    units = [("node", x, None) for x in nodes_t] + [("node", x, None) for x in nodes_o]
                body = section_slice(units, f"ch{i:02d}/sec{j:02d} — {title}")
                (cdir / f"sec{j:02d}.md").write_text(body)
                written.append((i, j, len(body)))
        else:
            level = E.section_level(rest)
            secs = E.split_sections(rest, level)
            for j, (sn, sen, szh, units) in enumerate(secs):
                title = (f"{sn} " if sn else "") + (szh or sen or f"ch{i:02d}/sec{j:02d} intro")
                body = section_slice(units, f"ch{i:02d}/sec{j:02d} — {title}")
                (cdir / f"sec{j:02d}.md").write_text(body)
                written.append((i, j, len(body)))
    # sanity: every tex section has a slice and vice versa
    tex = sorted(p.relative_to(ROOT / "tex").with_suffix("") for p in (ROOT / "tex").glob("ch*/sec*.tex"))
    sl = sorted(p.relative_to(SLICES).with_suffix("") for p in SLICES.glob("ch*/sec*.md"))
    print(f"slices written: {len(written)}  tex sections: {len(tex)}  slice files: {len(sl)}")
    if set(tex) != set(sl):
        print("MISSING SLICE:", sorted(set(tex) - set(sl)))
        print("ORPHAN SLICE:", sorted(set(sl) - set(tex)))
        sys.exit(1)
    empty = [f"{a}/{b}" for a, b, n in written if n < 200]
    print("suspiciously small slices:", empty)


if __name__ == "__main__":
    main()
