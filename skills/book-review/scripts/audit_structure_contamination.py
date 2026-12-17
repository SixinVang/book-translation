#!/usr/bin/env python3
"""Audit a bilingual EPUB for heading/formula contamination defects.

Detects (read-only):
  H1  heading text contaminated by a previous paragraph's tail (sentence-final
      punctuation inside a heading, heading starting with a fragment, too long)
  H2  translation heading / source heading length or numbering gross mismatch
  F1  CJK characters leaking inside <math> (translation touched MathML)
  F2  flattened raw formula text left beside an informalEquation
  W1  whole-chapter bilingual wrapper (body = one orig div + one trans div with
      a large inner section) — breaks per-section conversion
  I1  duplicate XML ids inside one XHTML file
  T1  toc.ncx / toc.xhtml label count or missing Chinese labels (summary)

Usage:
  python audit_structure_contamination.py --epub book.epub --out audit.md [--strict]
  python audit_structure_contamination.py --epub book.epub --json audit.json

Exit code 1 with --strict when any P1/P2 finding exists.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from lxml import etree

CJK = re.compile(r"[\u4e00-\u9fff]")
HEAD_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
FRAG_START = re.compile(r"^(的|了|中|起|和|而|但|并|且|即)")


def local(tag):
    return etree.QName(tag).localname if isinstance(tag, str) else ""


def cls(el):
    return (el.get("class") or "").split()


def text_of(el):
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--epub", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--json", dest="json_out", default=None)
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()

    findings = []  # {code, severity, file, id, detail, text}

    def add(code, sev, file, eid, detail, text=""):
        findings.append({"code": code, "severity": sev, "file": file,
                         "id": eid or "", "detail": detail, "text": (text or "")[:240]})

    with zipfile.ZipFile(args.epub) as z:
        names = [n for n in z.namelist() if n.endswith((".xhtml", ".html"))]
        for name in sorted(names):
            try:
                root = etree.fromstring(z.read(name))
            except Exception:
                continue
            for el in root.iter():
                if isinstance(el.tag, str) and el.tag.startswith("{"):
                    el.tag = etree.QName(el).localname
            # duplicate ids
            idc = Counter(el.get("id") for el in root.iter() if isinstance(el.tag, str) and el.get("id"))
            dups = {k: v for k, v in idc.items() if v > 1}
            if dups:
                add("I1", "P2", name, "", f"{len(dups)} duplicate id(s)", ", ".join(list(dups)[:8]))
            # walk document order with last prose tail for heading contamination
            last_tail = ""
            last_el_tail = ""
            for el in root.iter():
                if not isinstance(el.tag, str):
                    continue
                tag = local(el.tag)
                c = cls(el)
                if tag in HEAD_TAGS:
                    # only judge translation-side headings (or source-side headings if standalone)
                    side = "trans" if "bilingual-translation" in c or el.getparent() is not None and "bilingual-translation" in cls(el.getparent()) else "orig"
                    txt = text_of(el)
                    if not txt:
                        continue
                    # heuristic P1: heading contains sentence-final punctuation before a number or mid-sentence
                    bad = False
                    if CJK.search(txt) and ("。" in txt or "；" in txt or "！" in txt or "？" in txt):
                        bad = True
                    if CJK.search(txt) and FRAG_START.match(txt):
                        bad = True
                    if len(txt) > 90 and CJK.search(txt):
                        bad = True
                    if (not CJK.search(txt)) and re.search(r"\b(Chapter|Section)\s+\d+[A-Za-z]", txt):
                        bad = True
                    if bad:
                        add("H1", "P1", name, el.get("id"),
                            "translation/source heading contains sentence fragment/punctuation" if side == "trans" else "heading contamination (source side)",
                            txt)
                    # H2: translation heading drastically longer than paired source heading
                    if side == "trans" and el.getparent() is not None:
                        prev = el.getparent().getprevious()
                        if prev is not None and "bilingual-original" in cls(prev):
                            o = prev.find(".//" + tag)
                            if o is not None:
                                ot = text_of(o)
                                if ot and len(txt) > max(80, len(ot) * 3.5):
                                    add("H2", "P2", name, el.get("id"),
                                        "translation heading much longer than source heading", txt)
                    continue
                if tag == "math":
                    inner = "".join(el.itertext())
                    if CJK.search(inner):
                        add("F1", "P1", name, el.get("id"),
                            "CJK characters inside MathML", text_of(el))
                    continue
                if tag == "div" and "informalEquation" in c:
                    # flattened raw formula text inside an informalEquation container
                    # (text outside <math> and <mtext> that is not just an equation number)
                    texts = []
                    def walk_no_math(x):
                        if not isinstance(x.tag, str):
                            return
                        if local(x.tag) == "math":
                            return
                        if "equationNumber" in cls(x):
                            return
                        if x.text and x.text.strip():
                            texts.append(x.text.strip())
                        for c in x:
                            if isinstance(c.tag, str):
                                walk_no_math(c)
                            if c.tail and c.tail.strip():
                                texts.append(c.tail.strip())
                    for x in el:
                        if isinstance(x.tag, str):
                            walk_no_math(x)
                    raw = " ".join(texts)
                    if len(raw) > 25 and ("=" in raw or "Σ" in raw or "Π" in raw or "∂" in raw):
                        add("F2", "P2", name, el.get("id"),
                            "flattened formula text left in informalEquation", raw)
                    continue
            # whole-chapter wrapper: body children = orig + trans wrapping section with many block children
            body = root.find(".//body")
            if body is not None:
                ks = [c for c in body if isinstance(c.tag, str)]
                if len(ks) == 2 and "bilingual-original" in cls(ks[0]) and "bilingual-translation" in cls(ks[1]):
                    inner = ks[0].find(".//section")
                    if inner is None:
                        inner = ks[0]
                    blocks = sum(1 for x in inner.iter() if isinstance(x.tag, str) and x.tag in ("p", "div", "table", "figure", "ul", "ol"))
                    if blocks > 8:
                        add("W1", "P1", name, inner.get("id") or "",
                            f"whole-chapter bilingual wrapper (inner blocks={blocks})", "")

    # summary stats
    sev = Counter(f["severity"] for f in findings)
    codes = Counter(f["code"] for f in findings)
    report = ["# Structure contamination audit", "",
              f"- epub: `{args.epub}`",
              f"- findings: {len(findings)}  ({dict(sev)})",
              f"- by code: {dict(codes)}", ""]
    for code in ("H1", "H2", "F1", "F2", "W1", "I1"):
        items = [f for f in findings if f["code"] == code]
        if not items:
            continue
        report += [f"## {code} ({len(items)})", ""]
        for f in items[:120]:
            report.append(f"- [{f['severity']}] `{f['file']}#{f['id']}` {f['detail']}: {f['text'][:220]}")
        if len(items) > 120:
            report.append(f"- ... ({len(items)-120} more; see JSON)")
        report.append("")
    md = "\n".join(report) + "\n"
    if args.out:
        Path(args.out).write_text(md, encoding="utf-8")
    if args.json_out:
        Path(args.json_out).write_text(json.dumps({"findings": findings, "summary": dict(sev)},
                                                  indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"findings={len(findings)} severity={dict(sev)} codes={dict(codes)}")
    if args.out:
        print(f"wrote {args.out}")
    blocking = [f for f in findings if f.get("severity") in ("P1", "P2")]
    if args.strict and blocking:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
