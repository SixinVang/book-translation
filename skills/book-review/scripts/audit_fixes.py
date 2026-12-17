#!/usr/bin/env python3
"""LLM audit of a translation's sentences, with an optional fix suggestion.

The term and TOC passes are literal: they swap strings without reading the
sentence. That is fast and reproducible, but a swap can be wrong in context
(an ambiguous term, a sentence that no longer parses, a rewrite the reviewer
proposed). This script puts the sentence in front of a model and asks two
questions: is the Chinese correct as it now stands, and if not, what should it
be.

Two modes feed it:

* ``--audit-terms``: every sentence of the finished EPUB that contains one of the
  given terms (the right-hand sides of the applied rules). Finds swaps that
  damaged a sentence.
* ``--audit-issues``: the passages a review finding still points at, with the
  English source alongside, so the model can correct against the source.

The output is a ``--fix-terms`` rule file (current sentence -> corrected
sentence) plus a report of what was judged fine. Rules are applied by the
translation pipeline in ``smart`` mode, which rewrites only the matched sentence
and validates the placeholders.

Usage:
    python scripts/audit_fixes.py --epub book.epub --audit-terms 配置器,共形 \\
        --out-dir review_out
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import httpx
from dotenv import load_dotenv
from lxml import etree

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / '.env')
_eng_env = Path(__file__).resolve().parents[3] / 'engine' / 'TranslateBooksWithLLMs' / '.env'
if _eng_env.exists():
    load_dotenv(_eng_env)

CJK_RE = re.compile(r'[\u4e00-\u9fff]')
BATCH = int(os.getenv('AUDIT_BATCH', '10'))
CONCURRENCY = int(os.getenv('AUDIT_CONCURRENCY', '16'))
MODEL = os.getenv('AUDIT_MODEL', 'deepseek-flash')
ENDPOINT = os.getenv('AUDIT_ENDPOINT', 'https://api.deepseek.com')
MAX_TOKENS = int(os.getenv('AUDIT_MAX_TOKENS', '16000'))
EFFORT = os.getenv('AUDIT_EFFORT', 'high')

SYSTEM = '''You audit sentences of a Simplified Chinese technical book translated \
from English (machine learning for trading).

For each numbered item you get the Chinese sentence, sometimes with the English \
source and the reason a reviewer flagged it. Decide one of:

- "ok": the Chinese is accurate, grammatical and reads naturally; the flagged \
concern is already resolved or was not a real problem.
- "fix": something is genuinely wrong (mistranslation, dropped nuance, broken \
grammar, wrong or inconsistent term). Then give the corrected Chinese for the \
whole sentence.

Rules:
- Be conservative: only "fix" a sentence you are confident is wrong. A wording \
you would merely prefer is "ok".
- When the note says a term was swapped in by an automated pass, judge the \
sentence as it stands. If the swapped term is right in context and the sentence \
reads correctly, answer "ok". Only "fix" it when the swap made the sentence \
wrong or ungrammatical.
- Keep code identifiers, file names, model names, numbers and units exactly.
- The correction replaces the sentence verbatim, so it must be self-contained \
and must not add explanations or brackets the source does not have.

Reply with JSON only, no prose:
{"results": {"<index>": {"verdict": "ok"|"fix", "corrected": "<Chinese>"}}}'''


class Item:
    def __init__(self, index: str, zh: str, en: str = '', reason: str = ''):
        self.index = index
        self.zh = zh
        self.en = en
        self.reason = reason
        self.verdict = ''
        self.corrected = ''

    def prompt(self) -> str:
        parts = [f'[{self.index}]', f'ZH: {self.zh}']
        if self.en:
            parts.append(f'EN: {self.en}')
        if self.reason:
            parts.append(f'reviewer: {self.reason}')
        return '\n'.join(parts)


def _sentence_of(text: str, needle: str) -> str:
    for sentence in re.split(r'(?<=[。！？；])', text):
        if needle in sentence:
            return sentence.strip()
    return text.strip()


def collect_term_sentences(epub: Path, terms: List[str], max_items: int) -> List[Item]:
    """Every translation sentence containing one of `terms` (deduped, capped)."""
    seen: Dict[str, str] = {}
    parser = etree.XMLParser(recover=True, huge_tree=True)
    with zipfile.ZipFile(epub) as archive:
        for name in sorted(n for n in archive.namelist() if n.endswith('.xhtml')):
            try:
                root = etree.fromstring(archive.read(name), parser)
            except (etree.XMLSyntaxError, ValueError):
                continue
            if root is None:
                continue
            for element in root.iter():
                if not isinstance(element.tag, str):
                    continue
                if 'bilingual-translation' not in (element.get('class') or ''):
                    continue
                text = ' '.join(''.join(element.itertext()).split())
                if len(text) < 8:
                    continue
                for term in terms:
                    if term and term in text:
                        sentence = _sentence_of(text, term)
                        if 8 <= len(sentence) <= 400:
                            seen.setdefault(sentence, term)
                        break
    items = []
    for index, (sentence, term) in enumerate(sorted(seen.items(), key=lambda kv: kv[1])):
        items.append(Item(str(index), sentence,
                          reason=f'an automated pass replaced a word with "{term}"'))
        if len(items) >= max_items:
            break
    return items


def collect_issue_sentences(epub: Path, issues_path: Path, types: List[str]) -> List[Item]:
    """The passages the review still flags, paired with their English source."""
    data = json.loads(issues_path.read_text(encoding='utf-8'))
    parser = etree.XMLParser(recover=True, huge_tree=True)
    sources: Dict[str, List[Tuple[str, str]]] = {}
    with zipfile.ZipFile(epub) as archive:
        for name in sorted(n for n in archive.namelist() if n.endswith('.xhtml')):
            try:
                root = etree.fromstring(archive.read(name), parser)
            except (etree.XMLSyntaxError, ValueError):
                continue
            if root is None:
                continue
            pending: List[str] = []
            pairs: List[Tuple[str, str]] = []
            for element in root.iter():
                if not isinstance(element.tag, str):
                    continue
                classes = (element.get('class') or '')
                text = ' '.join(''.join(element.itertext()).split())
                if 'bilingual-original' in classes:
                    pending.append(text)
                elif 'bilingual-translation' in classes and pending:
                    pairs.append((' '.join(pending), text))
                    pending = []
            sources[name] = pairs

    items: List[Item] = []
    seen = set()
    for issue in data.get('issues', []):
        if issue.get('confidence') != 'high':
            continue
        if types and issue.get('issue_type') not in types:
            continue
        href = issue['pair_id'].split('#')[0]
        quote = ' '.join((issue.get('translation_quote') or '').split())
        if not quote or quote in seen:
            continue
        english = ''
        still_there = False
        for source_text, translation_text in sources.get(href, []):
            if quote in translation_text:
                english = source_text
                still_there = True
                break
        if not still_there:
            # The quote was already fixed by the term pass; auditing it would ask
            # the model to correct text that no longer exists, and it would
            # dutifully "fix" it to the reviewer's suggestion again.
            continue
        seen.add(quote)
        items.append(Item(str(len(items)), quote, en=english,
                          reason=f"{issue.get('issue_type')}: {issue.get('explanation', '')}"
                                 + (f" | suggested: {issue['suggested_fix']}"
                                    if issue.get('suggested_fix') else '')))
    return items


async def _call(client: httpx.AsyncClient, key: str, batch: List[Item]) -> Dict[str, dict]:
    body = {
        'model': MODEL,
        'messages': [{'role': 'system', 'content': SYSTEM},
                     {'role': 'user', 'content': '\n\n'.join(item.prompt() for item in batch)}],
        'max_tokens': MAX_TOKENS,
        'temperature': 0.2,
        'reasoning_effort': EFFORT,
    }
    resp = await client.post(
        ENDPOINT.rstrip('/') + ('/chat/completions' if not ENDPOINT.endswith('/chat/completions') else ''),
        json=body, headers={'Authorization': f'Bearer {key}'}, timeout=600)
    resp.raise_for_status()
    content = (resp.json()['choices'][0]['message'].get('content') or '')
    fence = re.search(r'```(?:json)?\s*(\{.*\})\s*```', content, re.S)
    if fence:
        content = fence.group(1)
    else:
        start, end = content.find('{'), content.rfind('}')
        content = content[start:end + 1] if start != -1 and end > start else '{}'
    try:
        return json.loads(content).get('results', {})
    except json.JSONDecodeError:
        return {}


async def run(args) -> int:
    key = os.getenv('DEEPSEEK_API_KEY', '')
    if not key:
        raise SystemExit('DEEPSEEK_API_KEY is missing from .env')
    epub = Path(args.epub)

    items: List[Item] = []
    if args.audit_issues:
        types = [t.strip() for t in args.issue_types.split(',') if t.strip()]
        items += collect_issue_sentences(epub, Path(args.audit_issues), types)
    if args.audit_terms:
        terms = [t.strip() for t in args.audit_terms.split(',') if t.strip()]
        items += collect_term_sentences(epub, terms, args.max_items)
    if not items:
        print('nothing to audit')
        return 0
    print(f'items to audit: {len(items)}')

    batches = [items[i:i + BATCH] for i in range(0, len(items), BATCH)]
    sem = asyncio.Semaphore(max(1, CONCURRENCY))
    started = time.time()
    done = 0

    async with httpx.AsyncClient(limits=httpx.Limits(max_connections=max(16, CONCURRENCY * 2),
                                                     max_keepalive_connections=32)) as client:
        async def one(batch: List[Item]) -> None:
            nonlocal done
            async with sem:
                for attempt in range(3):
                    try:
                        results = await _call(client, key, batch)
                    except Exception as exc:  # noqa: BLE001
                        print(f'  batch failed ({type(exc).__name__}), retry {attempt + 1}')
                        await asyncio.sleep(2 * (attempt + 1))
                        continue
                    for item in batch:
                        answer = results.get(item.index) or {}
                        item.verdict = str(answer.get('verdict', '')).lower()
                        item.corrected = ' '.join(str(answer.get('corrected', '') or '').split())
                    done += len(batch)
                    print(f'  {done}/{len(items)} audited ({time.time() - started:.0f}s)', flush=True)
                    return

        await asyncio.gather(*[one(b) for b in batches])

    ok = [i for i in items if i.verdict == 'ok']
    fixes = [i for i in items if i.verdict == 'fix' and i.corrected and i.corrected != i.zh]
    unknown = [i for i in items if i not in ok and i not in fixes]

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rules = out_dir / 'audit_rules.txt'
    lines = ['# Corrections proposed by scripts/audit_fixes.py']
    for item in fixes:
        left = item.zh.replace('->', '→')
        right = item.corrected.replace('->', '→')
        lines.append(f'{left} -> {right}')
    rules.write_text('\n'.join(lines) + '\n', encoding='utf-8')

    report = out_dir / 'audit_report.md'
    md = ['# Sentence audit', '',
          f'{len(items)} sentence(s): **{len(ok)}** judged correct, **{len(fixes)}** corrected, '
          f'{len(unknown)} without an answer.', '']
    for item in fixes:
        md += [f'## FIX · {item.index}', '',
               f'- was: {item.zh}', f'- now: {item.corrected}']
        if item.en:
            md.append(f'- EN: {item.en}')
        if item.reason:
            md.append(f'- why flagged: {item.reason}')
        md.append('')
    for item in unknown:
        md += [f'## NO ANSWER · {item.index}', '', f'- was: {item.zh}', '']
    report.write_text('\n'.join(md), encoding='utf-8')

    print(f'ok: {len(ok)}  fixes: {len(fixes)}  no answer: {len(unknown)}  '
          f'({time.time() - started:.0f}s)')
    print(f'rules: {rules}')
    print(f'report: {report}')
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--epub', required=True)
    parser.add_argument('--audit-terms', dest='audit_terms',
                        help='comma-separated terms: audit every sentence containing one')
    parser.add_argument('--audit-issues', dest='audit_issues',
                        help='issues.json: audit the passages it still flags, with the source')
    parser.add_argument('--issue-types', dest='issue_types', default='terminology,untranslated',
                        help='issue types to take from --audit-issues')
    parser.add_argument('--max-items', dest='max_items', type=int, default=400)
    parser.add_argument('--out-dir', dest='out_dir', default='review_out')
    args = parser.parse_args(argv)
    return asyncio.run(run(args))


if __name__ == '__main__':
    sys.exit(main())
