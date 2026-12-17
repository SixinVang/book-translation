#!/usr/bin/env python3
"""Two-phase mechanical repair for bilingual EPUB heading/formula contamination.

Phase 1 — scan (one pass reports every case + exact location):
  python repair_structure_contamination.py scan --epub in.epub \
      --report scan.md --json scan.json

Phase 2 — fix (applies deterministic repairs, writes a new EPUB, idempotent):
  python repair_structure_contamination.py fix --epub in.epub --out out.epub \
      --report fix.md --json fix.json

What is found/fixed:
  HEADING   translation-side <h1>-<h6> (and toc.xhtml/toc.ncx labels) where a
            previous paragraph tail is glued before the section number:
            "…求出这一最优解。2.3 Black-Litterman …" -> heading "2.3 Black-Litterman …",
            prefix moved to the end of the previous translation paragraph.
  MATH_CJK  <math> in translation sides containing CJK; replaced with the
            corresponding original-side <math> (matched by altimg / order).
  FLAT_EQ   div.informalEquation translation side carrying flattened raw formula
            text; replaced by a copy of the original-side math-only content.
  WHOLE     body is one biling-original + one biling-translation div wrapping a
            whole chapter (c004/c007/c010 pattern); split into per-block pairs
            recursively (headers, paragraphs, equations, nested sections).
  TOC       contaminated toc.xhtml / toc.ncx labels cleaned with the same split.

Ambiguous cases are listed as OPEN and never guessed.
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

from lxml import etree

CJK = re.compile(r"[\u4e00-\u9fff]")
HEAD_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
# section/part/chapter/appendix number at start of a clean heading suffix
NUM_START = re.compile(
    r"^(?:\d+(?:\.\d+)+\s*|第\s*\d+\s*[章部分节]|第\s*[一二三四五六七八九十]+\s*[章部分节]|"
    r"Chapter\s+\d+|Part\s+[A-Za-z0-9]+|Appendix\s+[A-Z0-9]+|[A-Z]\.\d+)"
)
SENT_RE = re.compile(r"[。；！？;;]\s*|\.\s+(?=\d)")


def local(tag):
    return etree.QName(tag).localname if isinstance(tag, str) else ""


def cls(el):
    return (el.get("class") or "").split()


def is_zh_side(el):
    if "bilingual-translation" in cls(el):
        return True
    p = el.getparent()
    while p is not None:
        if "bilingual-translation" in cls(p):
            return True
        p = p.getparent()
    return False


def is_orig_side(el):
    if "bilingual-original" in cls(el):
        return True
    p = el.getparent()
    while p is not None:
        if "bilingual-original" in cls(p):
            return True
        p = p.getparent()
    return False


def text_of(el):
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip()


def outside_math_text(el):
    parts = []
    def walk(x):
        if not isinstance(x.tag, str):
            return
        if local(x.tag) == "math":
            return
        if x.text and x.text.strip():
            # skip equationNumber spans
            if "equationNumber" in cls(x) or any("equationNumber" in cls(a) for a in x.iterancestors()):
                pass
            else:
                parts.append(x.text.strip())
        for c in x:
            if isinstance(c.tag, str):
                walk(c)
            if c.tail and c.tail.strip():
                parts.append(c.tail.strip())
    walk(el)
    return re.sub(r"\s+", " ", " ".join(parts)).strip()


def split_heading(txt: str, allow_generic: bool = True):
    """Return (prefix_to_move, clean_heading) or None if not contaminated."""
    t = re.sub(r"\s+", " ", txt).strip()
    if not t:
        return None
    # find sentence punctuation followed (after optional spaces) by a heading number start
    for m in SENT_RE.finditer(t):
        rest = t[m.end():]
        if NUM_START.match(rest):
            prefix = t[:m.end()].strip()
            clean = rest.strip()
            if prefix and clean:
                return prefix, clean
    # generic contamination without a numeric prefix: suffix after sentence punctuation
    if allow_generic:
        for m in re.finditer(r"[。；！？]\s*", t):
            rest = t[m.end():].strip().rstrip("。.;；,，")
            if rest and len(rest) <= 60 and "。" not in rest and "；" not in rest:
                prefix = t[:m.end()].strip()
                if prefix:
                    return prefix, rest
    # leading fragment particle followed by heading keyword (e.g. "即定理 3.3。")
    m = re.match(r"^((?:的|了|中|起|和|而|但|并|且|即)+)(?=(?:定理|命题|引理|推论|定义|证明|例|注|算法|第|\d))", t)
    if m:
        prefix = m.group(1)
        clean = t[m.end():].strip().rstrip("。.;；,，")
        if clean:
            return prefix, clean
    # heading starts with fragment particle and contains a number later
    if re.match(r"^(的|了|中|起|和|而|但|并|且|即)", t):
        m = re.search(r"\d+(?:\.\d+)+|第\s*\d+\s*[章部分节]", t)
        if m and m.start() > 0:
            prefix = t[:m.start()].strip()
            clean = t[m.start():].strip().rstrip("。.;；,，")
            return prefix, clean
    return None


def heading_needs_report(txt: str) -> bool:
    if split_heading(txt):
        return True
    if CJK.search(txt) and re.search(r"[。；！？].+", txt):
        return True
    if CJK.search(txt) and len(txt) > 90:
        return True
    if CJK.search(txt) and re.match(r"^(的|了|中|起|和|而|但|并|且|即)", txt):
        return True
    if (not CJK.search(txt)) and re.search(r"\b(Chapter|Section)\s+\d+[A-Za-z]", txt):
        return True
    return False


def prev_translation_block(root, container):
    """Closest preceding prose translation p/li in document order (doc-order walk)."""
    elems = list(root.iter())
    try:
        idx = elems.index(container)
    except ValueError:
        idx = len(elems)
    for el in reversed(elems[:idx]):
        if not isinstance(el.tag, str) or el.tag not in ("p", "li"):
            continue
        if not is_zh_side(el):
            continue
        if any(isinstance(a.tag, str) and a.tag == "header" for a in el.iterancestors()):
            continue
        txt = text_of(el).strip()
        if not txt or re.match(r"^[■□∎。.;；,，\s]*$", txt):
            continue
        if is_formula_only(el):
            continue
        return el
    return None


def source_heading_for(el):
    """Find paired original-side heading text for a translation heading."""
    anc = el
    while anc is not None and not (isinstance(anc.tag, str) and "bilingual-translation" in cls(anc)):
        anc = anc.getparent()
    if anc is None or anc.getparent() is None:
        return ""
    prev = anc.getprevious()
    if prev is None or "bilingual-original" not in cls(prev):
        return ""
    for h in prev.iter():
        if isinstance(h.tag, str) and h.tag == el.tag:
            return text_of(h)
    return ""


HEAD_KEYWORDS = [
    ("Proof", ("证明",)),
    ("Proposition", ("命题",)), ("Theorem", ("定理",)), ("Lemma", ("引理",)),
    ("Corollary", ("推论",)), ("Definition", ("定义",)), ("Example", ("示例", "例")),
    ("Remark", ("备注", "注")), ("Note", ("备注", "注")), ("Algorithm", ("算法",)),
]


def split_heading_by_source(txt, src_txt):
    """Use paired source heading keyword to split a contaminated translation heading.
    Prefers the longest keyword and never splits a clean heading that starts with it."""
    if not src_txt:
        return None
    for en_kw, zh_kws in HEAD_KEYWORDS:
        if re.match(r"^" + en_kw + r"\b", src_txt.strip(), re.I):
            for kw in sorted(zh_kws, key=len, reverse=True):
                pos = txt.find(kw)
                if pos == 0:
                    return None  # heading already starts with the right label
                if pos > 0:
                    prefix = txt[:pos].strip()
                    clean = txt[pos:].strip().rstrip("。.;；,，")
                    # avoid splitting if a longer keyword containing this one already starts
                    if any(txt.startswith(longer) for longer in zh_kws if len(longer) > len(kw)):
                        continue
                    if prefix and clean and len(prefix) >= 2:
                        return prefix, clean
    return None


def append_to_target(target, text):
    """Append text at the very end of target paragraph (never inside math)."""
    kids = [x for x in target if isinstance(x.tag, str)]
    if kids:
        kids[-1].tail = (kids[-1].tail or "") + text
    else:
        target.text = (target.text or "") + text


def is_formula_only(el) -> bool:
    """True when a side contains math and essentially no prose outside math/equationNumber."""
    if el.find(".//math") is None and "math" not in local(el.tag) and el.find(".//div[@class='informalEquation']") is None:
        return False
    return len(outside_math_text(el)) == 0


def make_div(ns, cls_name):
    tag = f"{{{ns}}}div" if ns else "div"
    d = etree.Element(tag)
    d.set("class", cls_name)
    return d


def flatten_side(root):
    """Flatten a whole-chapter side (section tree) into ordered block elements.
    Returns list of [block, [section ids to preserve as anchors]]; each id attaches once."""
    out = []
    def walk(el):
        own_ids = []
        if local(el.tag) == "section" and el.get("id"):
            own_ids.append(el.get("id"))
        first_idx = len(out)
        for ch in el:
            if not isinstance(ch.tag, str):
                continue
            if local(ch.tag) == "section" and not cls(ch):
                walk(ch)
            else:
                out.append([ch, []])
        if own_ids and first_idx < len(out):
            out[first_idx][1] = own_ids + out[first_idx][1]
    walk(root)
    return [(b, ids) for b, ids in out]


def salvage_math_cjk(m):
    """Remove and return CJK text/punctuation that was injected INSIDE <math>.
    Never touches the root math element's own tail (that is prose outside MathML)."""
    parts = []
    for x in list(m.iter()):
        if x.text:
            found = re.findall(r"[\u4e00-\u9fff，。；：！？、]+", x.text)
            if found:
                parts.extend(found)
                x.text = re.sub(r"[\u4e00-\u9fff，。；：！？、]+", "", x.text)
        if x.tail and x is not m:  # root tail belongs to surrounding prose
            found = re.findall(r"[\u4e00-\u9fff，。；：！？、]+", x.tail)
            if found:
                parts.extend(found)
                x.tail = re.sub(r"[\u4e00-\u9fff，。；：！？、]+", "", x.tail)
    return "".join(parts)


def clean_math_side(trans_el, orig_el):
    """Replace translation-side <math> with matching original <math>; salvage CJK."""
    changes = 0
    omaths = [m for m in orig_el.iter() if isinstance(m.tag, str) and local(m.tag) == "math"]
    by_alt = {}
    for m in omaths:
        alt = m.get("altimg") or ""
        if alt:
            by_alt.setdefault(Path(alt).name, []).append(m)
    oidx = 0
    for m in list(trans_el.iter()):
        if not isinstance(m.tag, str) or local(m.tag) != "math":
            continue
        alt = m.get("altimg") or ""
        rep = None
        if alt and by_alt.get(Path(alt).name):
            rep = by_alt[Path(alt).name].pop(0)
        elif not alt and oidx < len(omaths) and not (omaths[oidx].get("altimg") or ""):
            rep = omaths[oidx]
        oidx += 1
        salvage = salvage_math_cjk(m)
        if rep is not None:
            parent = m.getparent()
            if parent is not None:
                new = copy.deepcopy(rep)
                new.tail = salvage + (m.tail or "")
                parent.replace(m, new)
                changes += 1
        else:
            if salvage:
                # restore salvaged prose just after the formula
                m.tail = salvage + (m.tail or "")
                changes += 1
            # also strip any remaining CJK inside (already removed by salvage)
    return changes


def whole_chapter_split(root):
    """Split body = orig div + trans div wrapping a chapter into per-block pairs."""
    body = root.find(".//body")
    if body is None:
        return 0
    ks = [c for c in body if isinstance(c.tag, str)]
    if not (len(ks) == 2 and "bilingual-original" in cls(ks[0]) and "bilingual-translation" in cls(ks[1])):
        return 0
    osec = ks[0].find(".//section")
    tsec = ks[1].find(".//section")
    if osec is None or tsec is None:
        return 0
    o_blocks = flatten_side(osec)
    t_blocks = flatten_side(tsec)
    if len(o_blocks) != len(t_blocks):
        return 0  # ambiguous -> scan reports it; do not guess
    ns = etree.QName(root).namespace if isinstance(root.tag, str) and root.tag.startswith("{") else ""
    # remove old wrappers, keep any non-orig/trans siblings if present
    for k in ks:
        body.remove(k)
    for o, t in zip(o_blocks, t_blocks):
        body.remove(o) if o.getparent() is not None else None
        body.remove(t) if t.getparent() is not None else None
        d_o = make_div(ns, "bilingual-original")
        d_t = make_div(ns, "bilingual-translation")
        d_o.append(o)
        d_t.append(t)
        body.append(d_o)
        body.append(d_t)
    return 1


def scan_document(name, raw):
    findings = []
    try:
        root = etree.fromstring(raw)
    except Exception as exc:  # noqa: BLE001
        findings.append({"code": "PARSE", "severity": "P1", "file": name, "id": "",
                         "detail": f"parse error: {exc}", "text": ""})
        return root, findings, {}
    for el in root.iter():
        if isinstance(el.tag, str) and el.tag.startswith("{"):
            el.tag = etree.QName(el).localname
    ns = etree.QName(raw[:0]) if False else ""
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        tag = el.tag
        if tag in HEAD_TAGS and is_zh_side(el):
            txt = text_of(el)
            sp = split_heading(txt) or split_heading_by_source(txt, source_heading_for(el))
            if sp or heading_needs_report(txt):
                findings.append({
                    "code": "HEADING", "severity": "P1", "file": name, "id": el.get("id") or "",
                    "detail": "translation heading contaminated" + (" (auto-splittable)" if sp else " (OPEN: manual)"),
                    "text": txt,
                    "prefix": sp[0] if sp else "", "clean": sp[1] if sp else "",
                    "context": text_of(el.getparent().getprevious())[-160:] if el.getparent() is not None and el.getparent().getprevious() is not None else "",
                })
        if tag == "math" and is_zh_side(el):
            inner = "".join(el.itertext())
            if CJK.search(inner) or re.search(r"[，。；：！？、]", inner):
                findings.append({"code": "MATH_CJK", "severity": "P2", "file": name,
                                 "id": el.get("id") or "", "detail": "CJK/punctuation inside translation MathML",
                                 "text": inner[:160]})
        if tag == "div" and "informalEquation" in cls(el):
            ks = [x for x in el if isinstance(x.tag, str)]
            i = 0
            while i + 1 < len(ks):
                o_div, t_div = ks[i], ks[i + 1]
                if "bilingual-original" in cls(o_div) and "bilingual-translation" in cls(t_div):
                    o_has_math = any(isinstance(x.tag, str) and x.tag == "math" for x in o_div.iter())
                    if o_has_math:
                        t_has_math = any(isinstance(x.tag, str) and x.tag == "math" for x in t_div.iter())
                        out_txt = outside_math_text(t_div)
                        if (not t_has_math) or len(out_txt) > 8:
                            findings.append({"code": "FLAT_EQ", "severity": "P2", "file": name,
                                             "id": el.get("id") or "",
                                             "detail": "flattened raw formula text in informalEquation translation side",
                                             "text": (out_txt or text_of(t_div))[:200]})
                    i += 2
                else:
                    i += 1
    for tdiv in root.iter():
        if not isinstance(tdiv.tag, str) or "bilingual-translation" not in cls(tdiv):
            continue
        prev = tdiv.getprevious()
        if prev is None or "bilingual-original" not in cls(prev):
            continue
        if prev.find(".//div[@class='informalEquation']") is not None or prev.find('.//math[@display="block"]') is not None:
            if tdiv.find(".//math") is None:
                txt = text_of(tdiv)
                if txt:
                    findings.append({"code": "FLAT_EQ", "severity": "P2", "file": name, "id": tdiv.get("id") or "",
                                     "detail": "display equation translation side has no math (flattened text)",
                                     "text": txt[:200]})
    body = root.find(".//body")
    if body is not None:
        ks = [c for c in body if isinstance(c.tag, str)]
        if len(ks) == 2 and "bilingual-original" in cls(ks[0]) and "bilingual-translation" in cls(ks[1]):
            osec = ks[0].find(".//section")
            tsec = ks[1].find(".//section")
            if osec is not None and tsec is not None:
                ob = [x[0] for x in flatten_side(osec)]; tb = [x[0] for x in flatten_side(tsec)]
                blocks = sum(1 for x in osec.iter() if isinstance(x.tag, str) and x.tag in ("p", "div", "table", "figure", "ul", "ol"))
                if blocks > 8:
                    findings.append({"code": "WHOLE", "severity": "P1", "file": name,
                                     "id": osec.get("id") or "",
                                     "detail": f"whole-chapter wrapper (orig blocks={len(ob)}, trans blocks={len(tb)}, splittable={len(ob)==len(tb)})",
                                     "text": ""})
                    if len(ob) != len(tb):
                        findings.append({"code": "WHOLE_MISMATCH", "severity": "P1", "file": name,
                                         "id": osec.get("id") or "",
                                         "detail": "whole-chapter sides have different block counts — OPEN",
                                         "text": ""})
    return root, findings, {"ns": ns}


def scan_aux(name, raw, is_ncx=False):
    findings = []
    try:
        root = etree.fromstring(raw)
    except Exception:
        return findings
    if is_ncx:
        for lbl in root.iter():
            if isinstance(lbl.tag, str) and local(lbl.tag) == "text":
                txt = (lbl.text or "").strip()
                if re.match(r"^(图|表|Figure|Table)\s", txt):
                    continue
                if txt and heading_needs_report(txt):
                    sp = split_heading(txt, allow_generic=False)
                    findings.append({"code": "TOC_NCX", "severity": "P2", "file": name, "id": "",
                                     "detail": "NCX label contaminated" + (" (auto-splittable)" if sp else " (OPEN)"),
                                     "text": txt, "prefix": sp[0] if sp else "", "clean": sp[1] if sp else ""})
    else:
        for el in root.iter():
            if isinstance(el.tag, str) and el.tag.startswith("{"):
                el.tag = etree.QName(el).localname
        for el in root.iter():
            if isinstance(el.tag, str) and el.tag == "a" and is_zh_side(el):
                txt = text_of(el)
                if not txt or re.match(r"^(图|表|Figure|Table)\s", txt):
                    continue
                if heading_needs_report(txt):
                    sp = split_heading(txt, allow_generic=False)
                    findings.append({"code": "TOC_XHTML", "severity": "P2", "file": name, "id": el.get("id") or "",
                                     "detail": "TOC label contaminated" + (" (auto-splittable)" if sp else " (OPEN)"),
                                     "text": txt, "prefix": sp[0] if sp else "", "clean": sp[1] if sp else ""})
    return findings


def fix_document(name, raw, scan_info):
    """Apply deterministic fixes; return (new_raw_or_None, actions, open_cases)."""
    root = etree.fromstring(raw)
    for el in root.iter():
        if isinstance(el.tag, str) and el.tag.startswith("{"):
            el.tag = etree.QName(el).localname
    ns = etree.QName(raw_root_ns(root)) if False else ""
    actions = []
    opens = []
    # 1) whole-chapter split first (changes DOM)
    body = root.find(".//body")
    if body is not None:
        ks = [c for c in body if isinstance(c.tag, str)]
        if len(ks) == 2 and "bilingual-original" in cls(ks[0]) and "bilingual-translation" in cls(ks[1]):
            osec = ks[0].find(".//section"); tsec = ks[1].find(".//section")
            if osec is not None and tsec is not None:
                ob_pairs = flatten_side(osec); tb = [x[0] for x in flatten_side(tsec)]
                ob = [x[0] for x in ob_pairs]
                blocks = sum(1 for x in osec.iter() if isinstance(x.tag, str) and x.tag in ("p", "div", "table", "figure", "ul", "ol"))
                if blocks > 8 and len(ob) == len(tb) and len(ob) > 0:
                    xns = etree.QName(root).namespace or ""
                    for k in ks:
                        body.remove(k)
                    existing_ids = set(x.get("id") for x in root.iter() if isinstance(x.tag, str) and x.get("id"))
                    removed_ids = set()
                    for (o, ids), t in zip(ob_pairs, tb):
                        removed_ids.update(ids)
                    for (o, ids), t in zip(ob_pairs, tb):
                        if o.getparent() is not None:
                            o.getparent().remove(o)
                        if t.getparent() is not None:
                            t.getparent().remove(t)
                        do = make_div(xns, "bilingual-original")
                        dt = make_div(xns, "bilingual-translation")
                        for idx, aid in enumerate(ids):
                            # keep anchor only when it is not already present on a surviving element
                            if aid in existing_ids and aid not in removed_ids:
                                continue
                            if idx == 0 and not do.get("id") and aid not in [x.get("id") for x in do.iter() if isinstance(x.tag, str)]:
                                # avoid clobbering an id that is still attached to moved block
                                if not any(isinstance(x.tag, str) and x.get("id") == aid for x in o.iter()):
                                    do.set("id", aid)
                                    continue
                            sp = etree.SubElement(do, f"{{{xns}}}span" if xns else "span")
                            sp.set("id", aid)
                        do.append(o); dt.append(t)
                        body.append(do); body.append(dt)
                    actions.append({"code": "WHOLE", "file": name, "detail": f"split whole-chapter wrapper into {len(ob)} block pairs"})
    # 2) headings: move prefix into previous translation paragraph, clean heading
    for el in list(root.iter()):
        if not isinstance(el.tag, str) or el.tag not in HEAD_TAGS or not is_zh_side(el):
            continue
        txt = text_of(el)
        sp = split_heading(txt) or split_heading_by_source(txt, source_heading_for(el))
        if sp:
            prefix, clean = sp
            container = el.getparent()
            target = prev_translation_block(root, container)
            if target is None:
                opens.append({"code": "HEADING_OPEN", "file": name, "id": el.get("id") or "",
                              "detail": "contaminated heading found but no previous prose paragraph to move prefix into", "text": txt})
                continue
            append_to_target(target, prefix)
            # set heading text: remove all children and set clean text
            for ch in list(el):
                el.remove(ch)
            el.text = clean
            actions.append({"code": "HEADING", "file": name, "id": el.get("id") or "",
                            "detail": f"moved prefix to previous paragraph; cleaned heading", "text": clean})
        elif heading_needs_report(txt):
            opens.append({"code": "HEADING_OPEN", "file": name, "id": el.get("id") or "",
                          "detail": "heading contaminated but no auto split", "text": txt})
    # 3) informalEquation: pair each orig/trans child; math pair trans gets orig math copy
    for el in list(root.iter()):
        if not isinstance(el.tag, str) or el.tag != "div" or "informalEquation" not in cls(el):
            continue
        ks = [x for x in el if isinstance(x.tag, str)]
        i = 0
        while i + 1 < len(ks):
            odiv, tdiv = ks[i], ks[i + 1]
            if "bilingual-original" in cls(odiv) and "bilingual-translation" in cls(tdiv):
                o_has_math = any(isinstance(x.tag, str) and x.tag == "math" for x in odiv.iter())
                if o_has_math:
                    t_has_math = any(isinstance(x.tag, str) and x.tag == "math" for x in tdiv.iter())
                    out_txt = outside_math_text(tdiv)
                    if (not t_has_math) or len(out_txt) > 8:
                        salvage_parts = []
                        for mm in list(tdiv.iter()):
                            if isinstance(mm.tag, str) and local(mm.tag) == "math":
                                salvage_parts.append(salvage_math_cjk(mm))
                        salvage = "".join(salvage_parts)
                        new_t = copy.deepcopy(odiv)
                        new_t.set("class", "bilingual-translation")
                        new_t.tail = salvage + (tdiv.tail or "")
                        el.replace(tdiv, new_t)
                        actions.append({"code": "FLAT_EQ", "file": name, "id": el.get("id") or "",
                                        "detail": "replaced equation math translation side with original math"})
                i += 2
            else:
                i += 1
    # 4) MathML CJK in all translation sides: replace each math with matching original sibling math
    # process pairs: for each bilingual-translation element with a bilingual-original previous sibling
    for tdiv in list(root.iter()):
        if not isinstance(tdiv.tag, str) or "bilingual-translation" not in cls(tdiv):
            continue
        prev = tdiv.getprevious()
        # climb for direct sibling pair if nested
        orig = None
        if prev is not None and "bilingual-original" in cls(prev):
            orig = prev
        if orig is None:
            continue
        is_display_eq = (orig.find('.//div[@class="informalEquation"]') is not None
                         or orig.find('.//math[@display="block"]') is not None)
        if is_display_eq and is_formula_only(orig):
            salvage_parts = []
            for mm in list(tdiv.iter()):
                if isinstance(mm.tag, str) and local(mm.tag) == "math":
                    salvage_parts.append(salvage_math_cjk(mm))
            salvage = "".join(salvage_parts)
            # rebuild translation side as math-only copy of original content
            for ch in list(tdiv):
                tdiv.remove(ch)
            tdiv.text = None
            for ch in orig:
                tdiv.append(copy.deepcopy(ch))
            if salvage:
                tdiv.tail = salvage + (tdiv.tail or "")
            actions.append({"code": "FLAT_EQ", "file": name, "id": tdiv.get("id") or "",
                            "detail": "rebuilt display-equation translation side from original math"})
            continue
        changed = clean_math_side(tdiv, orig)
        if changed:
            actions.append({"code": "MATH_CJK", "file": name, "id": tdiv.get("id") or "",
                            "detail": f"replaced/cleaned {changed} MathML node(s) from original side"})
    # count remaining CJK math -> open
    for m in root.iter():
        if isinstance(m.tag, str) and m.tag == "math" and is_zh_side(m):
            if CJK.search("".join(m.itertext())):
                opens.append({"code": "MATH_CJK_OPEN", "file": name, "id": m.get("id") or "",
                              "detail": "CJK still inside MathML", "text": "".join(m.itertext())[:120]})
    # serialize only if changed
    new = etree.tostring(root, encoding="utf-8", xml_declaration=True)
    return new, actions, opens


def raw_root_ns(root):
    return etree.QName(root).namespace if isinstance(root.tag, str) and root.tag.startswith("{") else ""


def fix_aux(name, raw, is_ncx=False):
    actions = []
    opens = []
    root = etree.fromstring(raw)
    if is_ncx:
        changed = False
        for lbl in root.iter():
            if isinstance(lbl.tag, str) and local(lbl.tag) == "text":
                txt = (lbl.text or "").strip()
                if re.match(r"^(图|表|Figure|Table)\s", txt):
                    continue
                sp = split_heading(txt, allow_generic=False)
                if sp:
                    lbl.text = sp[1]
                    actions.append({"code": "TOC_NCX", "file": name, "detail": f"cleaned NCX label -> {sp[1]}", "text": sp[1]})
                    changed = True
                elif txt and heading_needs_report(txt):
                    opens.append({"code": "TOC_NCX_OPEN", "file": name, "detail": "NCX label contaminated", "text": txt})
        return (etree.tostring(root, encoding="utf-8", xml_declaration=True) if changed else None), actions, opens
    for el in root.iter():
        if isinstance(el.tag, str) and el.tag.startswith("{"):
            el.tag = etree.QName(el).localname
    changed = False
    for a in root.iter():
        if isinstance(a.tag, str) and a.tag == "a" and is_zh_side(a):
            txt = text_of(a)
            if re.match(r"^(图|表|Figure|Table)\s", txt):
                continue
            sp = split_heading(txt, allow_generic=False)
            if sp:
                for ch in list(a):
                    a.remove(ch)
                a.text = sp[1]
                actions.append({"code": "TOC_XHTML", "file": name, "detail": f"cleaned TOC label -> {sp[1]}", "text": sp[1]})
                changed = True
            elif txt and heading_needs_report(txt):
                opens.append({"code": "TOC_XHTML_OPEN", "file": name, "id": a.get("id") or "", "detail": "TOC label contaminated", "text": txt})
    return (etree.tostring(root, encoding="utf-8", xml_declaration=True) if changed else None), actions, opens


def load_entries(epub_path):
    with zipfile.ZipFile(epub_path) as z:
        infos = z.infolist()
        payload = {i.filename: z.read(i.filename) for i in infos}
    return infos, payload


def write_epub(out_path, infos, payload):
    with zipfile.ZipFile(out_path, "w") as zout:
        for info in infos:
            ni = zipfile.ZipInfo(info.filename, date_time=info.date_time)
            ni.compress_type = info.compress_type
            ni.external_attr = info.external_attr
            zout.writestr(ni, payload[info.filename])


def write_reports(prefix, mode, findings, actions, opens):
    if not prefix:
        return
    md = [f"# structure contamination {mode} report", "",
          f"- findings: {len(findings)}  actions: {len(actions)}  open: {len(opens)}", ""]
    if findings:
        md += ["## Findings (scan)", ""]
        for f in findings[:500]:
            md.append(f"- [{f['severity']}] `{f['code']}` `{f['file']}#{f.get('id','')}` {f.get('detail','')}: {f.get('text','')[:220]}")
        if len(findings) > 500:
            md.append(f"- ... ({len(findings)-500} more in JSON)")
        md.append("")
    if actions:
        md += ["## Actions (fix)", ""]
        for a in actions[:500]:
            md.append(f"- `{a['code']}` `{a['file']}#{a.get('id','')}` {a.get('detail','')}: {a.get('text','')[:200]}")
        if len(actions) > 500:
            md.append(f"- ... ({len(actions)-500} more in JSON)")
        md.append("")
    if opens:
        md += ["## OPEN (manual)", ""]
        for o in opens[:300]:
            md.append(f"- `{o['code']}` `{o['file']}#{o.get('id','')}` {o.get('detail','')}: {o.get('text','')[:200]}")
        md.append("")
    Path(prefix + ".md").write_text("\n".join(md) + "\n", encoding="utf-8")
    Path(prefix + ".json").write_text(json.dumps(
        {"findings": findings, "actions": actions, "opens": opens}, indent=1, ensure_ascii=False), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["scan", "fix"])
    ap.add_argument("--epub", required=True)
    ap.add_argument("--out", default=None, help="output epub (fix mode)")
    ap.add_argument("--report", default=None, help="report path prefix (no extension)")
    ap.add_argument("--json", dest="json_out", default=None)
    args = ap.parse_args()

    infos, payload = load_entries(args.epub)
    findings, actions, opens = [], [], []
    new_payload = dict(payload)
    for info in infos:
        name = info.filename
        if not name.endswith((".xhtml", ".html", ".ncx")):
            continue
        raw = payload[name]
        if args.mode == "scan":
            if name.endswith(".ncx"):
                f = scan_aux(name, raw, is_ncx=True)
                findings += f
            elif name.endswith(("toc.xhtml", "toc.html")):
                findings += scan_doc_headers_only(name, raw)
                findings += scan_aux(name, raw, is_ncx=False)
            else:
                _, f, _ = scan_document(name, raw)
                findings += f
        else:
            if name.endswith(".ncx"):
                new, acts, op = fix_aux(name, raw, is_ncx=True)
                actions += acts; opens += op
                if new is not None:
                    new_payload[name] = new
            elif name.endswith(("toc.xhtml", "toc.html")):
                new, acts, op = fix_aux(name, raw, is_ncx=False)
                actions += acts; opens += op
                if new is not None:
                    new_payload[name] = new
            else:
                new, acts, op = fix_document(name, raw, {})
                actions += acts; opens += op
                if new is not None:
                    new_payload[name] = new

    if args.mode == "scan":
        print(f"scan findings: {len(findings)}")
        by = {}
        for f in findings:
            by[f["code"]] = by.get(f["code"], 0) + 1
        print("by code:", by)
        for f in findings[:30]:
            print(f"  [{f['severity']}] {f['code']} {f['file']}#{f.get('id','')}: {f.get('detail','')} :: {f.get('text','')[:100]}")
        if len(findings) > 30:
            print(f"  ... ({len(findings)-30} more; see report)")
        write_reports(args.report, "scan", findings, [], [])
        if args.json_out:
            Path(args.json_out).write_text(json.dumps({"findings": findings}, indent=1, ensure_ascii=False), encoding="utf-8")
        return 0
    else:
        out = args.out
        if not out:
            raise SystemExit("fix mode requires --out")
        shutil.copy2(args.epub, out)
        write_epub(out, infos, new_payload)
        print(f"fix actions: {len(actions)}  open: {len(opens)}  wrote {out}")
        by = {}
        for a in actions:
            by[a["code"]] = by.get(a["code"], 0) + 1
        print("actions by code:", by)
        for a in actions[:20]:
            print(f"  {a['code']} {a['file']}#{a.get('id','')}: {a.get('detail','')[:120]}")
        write_reports(args.report, "fix", [], actions, opens)
        if args.json_out:
            Path(args.json_out).write_text(json.dumps({"actions": actions, "opens": opens}, indent=1, ensure_ascii=False), encoding="utf-8")
        return 0


def scan_doc_headers_only(name, raw):
    findings = []
    try:
        root = etree.fromstring(raw)
    except Exception:
        return findings
    for el in root.iter():
        if isinstance(el.tag, str) and el.tag.startswith("{"):
            el.tag = etree.QName(el).localname
    for el in root.iter():
        if isinstance(el.tag, str) and el.tag in HEAD_TAGS and is_zh_side(el):
            txt = text_of(el)
            if heading_needs_report(txt):
                sp = split_heading(txt)
                findings.append({"code": "HEADING", "severity": "P1", "file": name, "id": el.get("id") or "",
                                 "detail": "translation heading contaminated", "text": txt})
    return findings


if __name__ == "__main__":
    raise SystemExit(main())
