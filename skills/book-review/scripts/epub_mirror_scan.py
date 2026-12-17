#!/usr/bin/env python3
"""Whole-EPUB check: for every English body block, does a Chinese mirror exist?

A block is any p/h1-h6/li/dt/dd/td/th/caption that carries more than six English
words of prose and no Chinese. For each such block the script finds the bilingual
pair it belongs to and looks for the structurally mirrored element inside the
Chinese side:

  paired      the block sits in a bilingual-original and the mirrored element in
              the sibling bilingual-translation holds Chinese -> translated.
  unpaired    the block has no bilingual wrapper at all, or its wrapper has no
              Chinese sibling -> the source was never translated.
  no-mirror   the wrapper exists but the mirror path is missing/English ->
              translation of this block was skipped.
"""

import json
import os
import re
import xml.etree.ElementTree as ET
from collections import Counter

OEBPS = "build/epub/OEBPS"
EXCLUDE = {"ix01.html"}
BLOCK_TAGS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "dt", "dd", "td", "th",
              "caption"}
CODE_TAGS = {"pre", "screen", "programlisting", "literallayout"}
CODE_CLASSES = {"literal", "computeroutput", "programlisting", "screen", "synopsis",
                "userinput", "prompt", "filename", "command", "option", "varname",
                "function", "parameter", "type", "envar", "markup", "replaceable"}
WRAPPERS = {"bilingual-original", "bilingual-translation"}
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
WORD_RE = re.compile(r"[A-Za-z][A-Za-z'\u2019-]*")

PROSE = set("""the a an and or of to in on for with is are was were be been being this that
these those from by as at it its if then than which when where will can could may might must
should shall not no you your we our they their them there here such into over under between
each other only also but so do does did has have had use used using see note following above
below before after during while all any some more most both either neither one two three
number support supported supports configure configured configuration file files directory
directories system systems server servers client clients value values set setting default
example following section described additional provide provides require required allow allows
need needs able available specify specified case cases way time times make makes made get gets
given similar same different first last next per via however therefore thus because although
whether through against without within across""".split())
PROSE_MIN = 0.18


def local(tag):
    return tag.rsplit("}", 1)[-1]


def classes(el):
    return set((el.get("class") or "").split())


def is_code(el):
    return local(el.tag) in CODE_TAGS or bool(classes(el) & CODE_CLASSES)


def norm(s, limit=None):
    s = re.sub(r"\s+", " ", s).strip()
    if limit and len(s) > limit:
        s = s[: limit - 1].rstrip() + "\u2026"
    return s


def prose_ratio(words):
    return sum(1 for w in words if w.lower() in PROSE) / len(words) if words else 0.0


def scan(path):
    root = ET.parse(path).getroot()
    parents = {c: p for p in root.iter() for c in p}
    findings = []
    for el in root.iter():
        name = local(el.tag)
        if name not in BLOCK_TAGS or is_code(el):
            continue
        # skip when any ancestor is code
        a = parents.get(el)
        bad = False
        while a is not None:
            if is_code(a):
                bad = True
                break
            a = parents.get(a)
        if bad:
            continue
        text = norm("".join(el.itertext()))
        if not text or CJK_RE.search(text):
            continue
        words = WORD_RE.findall(text)
        if len(words) <= 6 or prose_ratio(words) < PROSE_MIN:
            continue
        # nearest wrapper
        node, wrapper = el, None
        while node is not None:
            if classes(node) & WRAPPERS:
                wrapper = node
                break
            node = parents.get(node)
        state = "unpaired"
        if wrapper is not None and "bilingual-original" in classes(wrapper):
            par = parents.get(wrapper)
            sib = None
            if par is not None:
                kids = list(par)
                for k in kids[kids.index(wrapper) + 1:]:
                    if local(k.tag) == "div" and "bilingual-translation" in classes(k):
                        sib = k
                        break
            if sib is not None:
                # mirrored position inside the Chinese side
                path = []
                n2 = el
                while n2 is not wrapper:
                    p2 = parents.get(n2)
                    path.append(list(p2).index(n2))
                    n2 = p2
                mirror = sib
                ok = True
                for i in reversed(path):
                    kids = list(mirror)
                    if i >= len(kids):
                        ok = False
                        break
                    mirror = kids[i]
                if ok and CJK_RE.search("".join(mirror.itertext())):
                    state = "paired"
                else:
                    state = "no-mirror"
        elif wrapper is not None:
            state = "paired" if CJK_RE.search("".join(wrapper.itertext())) else "no-mirror"
        findings.append({"state": state, "tag": name, "words": len(words),
                         "text": norm(text, 400)})
    return findings


def main():
    files = sorted(f for f in os.listdir(OEBPS) if f.endswith((".html", ".xhtml"))
                   and f not in EXCLUDE)
    allf = {}
    for f in files:
        hits = [h for h in scan(os.path.join(OEBPS, f)) if h["state"] != "paired"]
        if hits:
            allf[f] = hits
    json.dump(allf, open("out/audit/_epub_unpaired.json", "w"),
              ensure_ascii=False, indent=1)

    # the "~840 blocks left in English" figure, reproduced: every Chinese-side
    # block with >6 English words and <2% CJK, split by whether it holds <pre>
    total = with_pre = 0
    for f in files:
        root = ET.parse(os.path.join(OEBPS, f)).getroot()
        for el in root.iter():
            if local(el.tag) != "div" or "bilingual-translation" not in classes(el):
                continue
            text = "".join(el.itertext()).strip()
            words = WORD_RE.findall(text)
            if len(words) <= 6:
                continue
            if len(CJK_RE.findall(text)) / max(1, len(text)) >= 0.02:
                continue
            total += 1
            if any(is_code(x) for x in el.iter()):
                with_pre += 1
    print(f"translation blocks left in English (the '840' figure): {total} "
          f"({with_pre} of them hold code, {total - with_pre} do not)")
    c = Counter(h["state"] for v in allf.values() for h in v)
    per = {f: len(v) for f, v in allf.items()}
    print("english prose blocks with no Chinese mirror:", sum(per.values()),
          "in", len(per), "files", dict(c))
    for f, n in sorted(per.items(), key=lambda kv: -kv[1]):
        print(f"{n:4d} {f}")


if __name__ == "__main__":
    main()
