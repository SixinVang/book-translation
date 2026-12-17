#!/usr/bin/env python3
"""Apply sentence-level corrections to the text of a bilingual EPUB.

``translate.py --fix-terms`` matches its rules against the document's text units,
so a rule whose left side was built from extracted text (whitespace collapsed,
inline tags flattened) silently matches nothing. This applies the leftovers by
comparing SHORT-AND-NORMALISED text instead: whitespace and zero-width
characters are dropped from both sides, the block whose text equals the left side
is found in the DOM, and its text is replaced.

Only ``bilingual-translation`` blocks are touched: the source copies exist to
show the original wording.

Usage:
    python scripts/apply_sentence_fixes.py -i book.epub -o fixed.epub --rules rules.txt
"""

from __future__ import annotations

import argparse
import re
import sys
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from lxml import etree

CJK_RE = re.compile(r'[\u4e00-\u9fff]')
WS_RE = re.compile(r'[\s\u200b\u200c\u200d\ufeff]+')


def normalize(text: str) -> str:
    return WS_RE.sub('', text or '')


def load_rules(path: Path) -> List[Tuple[str, str]]:
    rules: List[Tuple[str, str]] = []
    for line in path.read_text(encoding='utf-8').splitlines():
        if not line.strip() or line.startswith('#') or '->' not in line:
            continue
        left, right = (part.strip() for part in line.split('->', 1))
        # A correction must be Chinese prose: index entries and code identifiers
        # are not sentences, and a rule built from one would corrupt a page.
        if len(left) < 12 or not CJK_RE.search(left) or not CJK_RE.search(right):
            continue
        if re.search(r'\d{2,4}$', normalize(left)):
            continue
        rules.append((left, right))
    return rules


def apply(epub: Path, out: Path, rules: List[Tuple[str, str]]) -> int:
    with zipfile.ZipFile(epub) as archive:
        names = archive.namelist()
        payload = {name: archive.read(name) for name in names}

    parser = etree.XMLParser(recover=True, huge_tree=True, remove_blank_text=False)
    applied: Dict[str, int] = {left: 0 for left, _ in rules}
    stripped_markup = 0

    for name in names:
        if not name.endswith(('.xhtml', '.html')):
            continue
        try:
            root = etree.fromstring(payload[name], parser)
        except (etree.XMLSyntaxError, ValueError):
            continue
        if root is None:
            continue
        changed = False
        for block in root.iter():
            if not isinstance(block.tag, str):
                continue
            if 'bilingual-translation' not in (block.get('class') or ''):
                continue
            plain = normalize(' '.join(''.join(block.itertext()).split()))
            for left, right in rules:
                needle = normalize(left)
                if not needle or needle not in plain:
                    continue
                has_children = any(isinstance(c.tag, str) for c in block)
                if has_children:
                    stripped_markup += 1
                    for child in list(block):
                        block.remove(child)
                block.text = right
                applied[left] += 1
                changed = True
                break
        if changed:
            payload[name] = etree.tostring(root, encoding='utf-8', xml_declaration=True)

    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name in names:
            if name == 'mimetype':
                archive.writestr(zipfile.ZipInfo('mimetype'), payload[name],
                                 compress_type=zipfile.ZIP_STORED)
                continue
            archive.writestr(name, payload[name])

    hit = sum(1 for count in applied.values() if count)
    print(f'rules: {len(rules)}  applied: {hit}  occurrences: {sum(applied.values())}  '
          f'blocks that lost inline markup: {stripped_markup}')
    for left, count in applied.items():
        if not count:
            print(f'  no match: {left[:70]}')
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('-i', '--input', required=True)
    parser.add_argument('-o', '--output', required=True)
    parser.add_argument('--rules', required=True)
    args = parser.parse_args(argv)
    rules = load_rules(Path(args.rules))
    if not rules:
        print('no usable rules')
        return 0
    return apply(Path(args.input), Path(args.output), rules)


if __name__ == '__main__':
    sys.exit(main())
