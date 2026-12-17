#!/usr/bin/env python3
"""Locate review findings inside a finished EPUB, so they can be checked by eye.

The review pass (``scripts/review_translation.py``) says *what* is wrong and
suggests a fix, but a list of quotes is not something a reader can act on: you
need to know which chapter, which sentence, and whether that sentence is really
there. This script turns the issue list into a per-chapter checklist:

* the chapter's number and title, in spine order;
* the sentence that carries the problem, with the offending span marked;
* the suggested replacement as a search/replace pair;
* a ✅/⚠️ flag saying whether the quoted span is verbatim in the file.

Nothing is modified. The output is meant to be read next to the book, and to be
re-run after a fix to compare before/after.

Usage:
    python scripts/term_locator.py --bilingual-epub "book (zh).epub" \\
        --issues review_out/issues.json --out review_out/term_locator.md \\
        --types terminology,untranslated --confidence high
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from lxml import etree

TAG_RE = re.compile(r'<[^>]+>')
SENTENCE_SPLIT = re.compile(r'(?<=[。！？；])')


@dataclass
class Located:
    chapter: str
    chapter_title: str
    order: int
    pair_id: str
    issue_type: str
    severity: str
    source_quote: str
    translation_quote: str
    explanation: str
    suggested_fix: str
    sentence: str
    verbatim: bool
    offset: int = 0


def _chapter_title(root) -> str:
    """Number and title of the document, e.g. ``13 · 时间序列的深度学习``.

    Word-built EPUBs put the chapter number in its own ``<h1>`` and the title in
    the next one, and a bilingual file repeats both (source copy, translation
    copy). The number comes from the numeric heading; the title prefers an
    element whose class says ``chapterTitle`` (so a section heading is not
    mistaken for it) and takes the LAST such heading, which is the translation
    in a bilingual file and the only one in a monolingual file.
    """
    numbered: List[str] = []
    titled: List[Tuple[str, str]] = []
    for element in root.iter():
        if not isinstance(element.tag, str):
            continue
        if element.tag.split('}')[-1].lower() not in ('h1', 'h2'):
            continue
        text = ' '.join(''.join(element.itertext()).split())
        if not text:
            continue
        if re.fullmatch(r'\d+', text):
            if text not in numbered:
                numbered.append(text)
        elif 'chaptertitle' in (element.get('class') or '').lower():
            if not titled or titled[-1][0] != text:
                titled.append((text, ''))
        if len(titled) >= 2 and numbered:
            break
    number = numbered[0] if numbered else ''
    title = titled[-1][0] if titled else ''
    if number and title:
        return f'{number} · {title}'
    return number or title


def _sentences(text: str) -> List[str]:
    return [s.strip() for s in SENTENCE_SPLIT.split(text) if s.strip()]


def collect(bilingual_epub: Path) -> Tuple[Dict[str, Tuple[int, str, str]], Dict[str, str]]:
    """(href -> (order, title, plain text)), (href -> raw text)."""
    info: Dict[str, Tuple[int, str, str]] = {}
    raw: Dict[str, str] = {}
    parser = etree.XMLParser(recover=True, huge_tree=True, remove_blank_text=True)
    with zipfile.ZipFile(bilingual_epub) as archive:
        names = [n for n in archive.namelist() if n.endswith(('.xhtml', '.html'))]
        for order, name in enumerate(names):
            data = archive.read(name)
            raw[name] = data.decode('utf-8', 'ignore')
            try:
                root = etree.fromstring(data, parser)
            except (etree.XMLSyntaxError, ValueError):
                continue
            if root is None:
                continue
            body_text = ' '.join(''.join(root.itertext()).split())
            info[name] = (order, _chapter_title(root), body_text)
    return info, raw


def locate(pair_id: str, quote: str, info, raw) -> Tuple[str, int, str, str, bool, int]:
    """(chapter title, order, sentence carrying the quote, chapter text, verbatim)."""
    href = pair_id.split('#')[0]
    meta = info.get(href)
    if meta is None:
        return href, 999, '', '', False, 0
    order, title, body = meta
    needle = ' '.join(quote.split())
    verbatim = bool(needle) and needle in body
    sentence = ''
    offset = 0
    if verbatim:
        for candidate in _sentences(body):
            if needle in candidate:
                sentence = candidate
                break
        offset = body.find(needle)
    return title, order, sentence, body, verbatim, max(offset, 0)


def render(entries: List[Located], args) -> str:
    lines = ['# Translation review — locator', '']
    lines.append(f'{len(entries)} finding(s) with types `{args.types}`, '
                 f'confidence `{args.confidence}`.')
    lines.append('')
    lines.append('`✅` = the quoted translation is verbatim in the EPUB (the finding '
                 'can be checked at that spot). `⚠️` = not found verbatim, so the '
                 'quote or the location needs a second look before trusting it.')
    lines.append('')
    lines.append('Search strings are the sentence text as it appears in the book '
                 '(use Calibre\'s editor search, or a plain text export).')
    lines.append('')

    current = None
    for index, entry in enumerate(entries, start=1):
        if entry.chapter_title != current:
            current = entry.chapter_title
            lines.append('')
            lines.append(f'## {current or entry.chapter}')
            lines.append('')
            lines.append('| # | 位置 | 问题 | 原文 | 现译文（含错处） | 建议改为 | 核验 |')
            lines.append('|---|---|---|---|---|---|---|')
        mark = '✅' if entry.verbatim else '⚠️'
        quote = entry.translation_quote.replace('|', '\\|')
        sentence = entry.sentence.replace('|', '\\|')
        shown = sentence if entry.verbatim else quote
        fix = entry.suggested_fix.replace('|', '\\|') or '—'
        lines.append(
            f'| {index} | `{entry.pair_id.split("#")[-1]}` | {entry.issue_type} / '
            f'{entry.severity} | {_clip(entry.source_quote)} | {_clip(shown, 160)} | '
            f'{_clip(fix)} | {mark} |')
        lines.append('')
        lines.append(f'  > {entry.explanation}')
    lines.append('')
    minimal = [e for e in entries if e.verbatim and is_minimal(e)]
    rewrites = [e for e in entries if e.verbatim and e.suggested_fix and not is_minimal(e)]
    lines.append('## A. Term swaps — safe as search/replace')
    lines.append('')
    lines.append(f'{len(minimal)} pair(s). These are the only ones worth handing to '
                 '`--fix-terms`; each replaces a short span with a short span.')
    lines.append('')
    for entry in minimal:
        lines.append(f'- `{entry.translation_quote}` → `{entry.suggested_fix}`  '
                     f'({entry.chapter_title or entry.chapter} / '
                     f'{entry.pair_id.split("#")[-1]})')
    lines.append('')
    lines.append('## B. Sentence rewrites — check by hand')
    lines.append('')
    lines.append(f'{len(rewrites)} pair(s). The reviewer is proposing a longer rewrite; '
                 'a blind replacement would damage the sentence.')
    lines.append('')
    for entry in rewrites:
        lines.append(f'- {entry.chapter_title or entry.chapter} / '
                     f'{entry.pair_id.split("#")[-1]}')
        lines.append(f'  - now: `{_clip(entry.translation_quote, 120)}`')
        lines.append(f'  - fix: `{_clip(entry.suggested_fix, 160)}`')
    return '\n'.join(lines) + '\n'


def is_minimal(entry: 'Located') -> bool:
    """True when the suggestion is a term swap, not a rewritten sentence.

    Only these are safe to hand to ``--fix-terms``: a replacement that is much
    longer than what it replaces, or that carries an ellipsis, means the reviewer
    is proposing a rewrite of the whole sentence, which a blind search/replace
    would mangle.
    """
    wrong, fix = entry.translation_quote.strip(), entry.suggested_fix.strip()
    if not wrong or not fix:
        return False
    if '…' in fix or '...' in fix:
        return False
    if len(wrong) < 2 or len(fix) > max(12, len(wrong) * 1.6):
        return False
    if wrong == fix:
        return False
    return True


def _clip(text: str, limit: int = 90) -> str:
    text = ' '.join((text or '').split())
    if len(text) <= limit:
        return text.replace('|', '\\|')
    return text[:limit].rstrip() + '…'


def is_rule_candidate(entry: 'Located') -> bool:
    """True when a finding can become a ``--fix-terms`` rule.

    A rule is a search/replace pair the fix pass applies literally. So the wrong
    side must be a short Chinese rendering that is verbatim in the book, and the
    right side must not contain it (the rule parser rejects a replacement that
    its own left side matches: it would loop).
    """
    if not (entry.verbatim and is_minimal(entry)):
        return False
    wrong = ' '.join(entry.translation_quote.split())
    fix = ' '.join(entry.suggested_fix.split())
    if not re.search(r'[\u4e00-\u9fff]', wrong):
        return False
    if len(wrong) > 40 or len(fix) > 60:
        return False
    if wrong in fix or '->' in wrong or '->' in fix:
        return False
    # Index entries and section headings reach the review as "term" findings.
    # A rule built from one would either miss (the page number is not in the
    # text) or duplicate a section number that is already there.
    if re.search(r'\d{2,4}$', wrong):
        return False
    if re.match(r'\d+(?:\.\d+)+\s', fix) and not re.match(r'\d+(?:\.\d+)+\s', wrong):
        return False
    return True


def write_rules(entries: List['Located'], path: Path) -> int:
    """Write the fix-terms rule file; returns the number of rules."""
    seen = set()
    lines = ['# Term swaps generated by scripts/term_locator.py',
             '# Format: wrong|alternative -> correct']
    written = 0
    for entry in entries:
        if not is_rule_candidate(entry):
            continue
        wrong = ' '.join(entry.translation_quote.split())
        fix = ' '.join(entry.suggested_fix.split())
        if wrong in seen:
            continue
        seen.add(wrong)
        lines.append(f'{wrong} -> {fix}')
        written += 1
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return written


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--bilingual-epub', required=True)
    parser.add_argument('--issues', required=True, help='issues.json from review_translation.py')
    parser.add_argument('--out', required=True)
    parser.add_argument('--types', default='terminology',
                        help='comma-separated issue types (default: terminology)')
    parser.add_argument('--confidence', default='high', choices=['high', 'low', 'all'])
    parser.add_argument('--max', type=int, default=0, help='cap the number of findings')
    parser.add_argument('--rules-out', dest='rules_out',
                        help='also write a --fix-terms rule file for the safe swaps')
    args = parser.parse_args(argv)

    types = {t.strip() for t in args.types.split(',') if t.strip()}
    data = json.loads(Path(args.issues).read_text(encoding='utf-8'))
    info, raw = collect(Path(args.bilingual_epub))

    entries: List[Located] = []
    for issue in data.get('issues', []):
        if issue.get('issue_type') not in types:
            continue
        if args.confidence != 'all' and issue.get('confidence') != args.confidence:
            continue
        title, order, sentence, _body, verbatim, offset = locate(
            issue['pair_id'], issue.get('translation_quote', ''), info, raw)
        entries.append(Located(
            chapter=issue['pair_id'].split('#')[0].split('/')[-1],
            chapter_title=title, order=order, pair_id=issue['pair_id'],
            issue_type=issue['issue_type'], severity=issue['severity'],
            source_quote=issue.get('source_quote', ''),
            translation_quote=issue.get('translation_quote', ''),
            explanation=issue.get('explanation', ''),
            suggested_fix=issue.get('suggested_fix', ''),
            sentence=sentence, verbatim=verbatim, offset=offset))
    # Reading order: spine position, then position inside the chapter.
    entries.sort(key=lambda e: (e.order, e.offset))
    if args.max:
        entries = entries[:args.max]

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(entries, args), encoding='utf-8')
    verbatim = sum(1 for e in entries if e.verbatim)
    print(f'findings: {len(entries)}  verbatim: {verbatim}  '
          f'not-found: {len(entries) - verbatim}')
    print(f'written: {out}')
    if args.rules_out:
        rules = write_rules(entries, Path(args.rules_out))
        print(f'rules: {rules}  written: {args.rules_out}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
