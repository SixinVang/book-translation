#!/usr/bin/env python3
"""Cross-model review of a finished translation.

Two reviewers read the source passage and the translation side by side and
return a structured list of defects. Nothing is rewritten: the output is a
report plus a machine-readable issue list, so a human (or a later ``--fix-terms``
run) decides what to change.

Reviewers, from ``.env``:

* ``deepseek-flash`` at ``reasoning_effort = max`` (OpenAI-compatible API)
* ``glm-5.4`` at ``reasoning_effort = high`` (z.ai CN coding endpoint, the same
  OpenAI-compatible ``/paas/v4`` base URL pi uses for provider ``zai-coding-cn``)

Each issue reported by both reviewers is high confidence; an issue reported by
one is listed for human review. Scores are deliberately not produced: a 1-10
judge score is not verifiable and cannot be acted on, a quoted defect can.

Inputs are a source text and its translation, either as plain text files whose
paragraphs are separated by blank lines (aligned by paragraph index) or as JSON
lists of objects carrying ``id`` and ``source`` / ``translation``.

Usage:
    python scripts/review_translation.py --source en.txt --translation zh.txt
    python scripts/review_translation.py --source en.json --translation zh.json --limit 5
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / '.env')
_eng_env = Path(__file__).resolve().parents[3] / 'engine' / 'TranslateBooksWithLLMs' / '.env'
if _eng_env.exists():
    load_dotenv(_eng_env)

ISSUE_TYPES = (
    'omission', 'addition', 'semantic_shift', 'terminology', 'number_or_unit',
    'referent', 'word_order', 'punctuation', 'register', 'untranslated',
)
SEVERITIES = ('critical', 'major', 'minor')

#: Reviewers whose answers agree on an issue raise it to high confidence.
REVIEWERS = {
    'deepseek': {
        'label': 'deepseek-flash (effort=max)',
        'endpoint': os.getenv('REVIEW_DEEPSEEK_ENDPOINT', 'https://api.deepseek.com'),
        'model': os.getenv('REVIEW_DEEPSEEK_MODEL', 'deepseek-flash'),
        'key_env': 'DEEPSEEK_API_KEY',
        'reasoning_effort': os.getenv('REVIEW_DEEPSEEK_REASONING_EFFORT', 'max'),
        # DeepSeek takes the whole book at once; the shared HTTP pool bounds it.
        'concurrency': int(os.getenv('REVIEW_CONCURRENCY_DEEPSEEK', '64')),
    },
    'glm': {
        'label': 'glm-5.4 (effort=high)',
        'endpoint': os.getenv('ZAI_ENDPOINT', 'https://open.bigmodel.cn/api/coding/paas/v4'),
        'model': os.getenv('ZAI_MODEL', 'glm-5.4'),
        'key_env': 'ZAI_CODING_CN_API_KEY',
        'reasoning_effort': os.getenv('ZAI_REASONING_EFFORT', 'high'),
        # The coding endpoint is a subscription gateway with its own quota; two
        # in flight is what it sustains without 429s.
        'concurrency': int(os.getenv('REVIEW_CONCURRENCY_GLM', '4')),
    },
}

MAX_TOKENS = int(os.getenv('REVIEW_MAX_TOKENS', '32000'))
TIMEOUT = float(os.getenv('REVIEW_TIMEOUT', '900'))

#: Statuses worth retrying in place: the gateways return them under load, and a
#: recorded failure would be skipped by a resume, silently losing coverage.
RETRYABLE_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}
RETRY_ATTEMPTS = int(os.getenv('REVIEW_RETRY_ATTEMPTS', '4'))
RETRY_BASE_DELAY = float(os.getenv('REVIEW_RETRY_BASE_DELAY', '5'))
RETRY_MAX_DELAY = float(os.getenv('REVIEW_RETRY_MAX_DELAY', '60'))

SYSTEM_PROMPT = """You are a bilingual reviewer of Simplified Chinese technical non-fiction \
translated from English. The reader is a native Chinese speaker who will not see the \
English original.

Your job is to find defects, not to praise or grade. Compare the source passage with the \
translation and report every place where the Chinese reader would get a different meaning, \
a missing claim, an extra claim, or a sentence they cannot parse.

Rules:
- Report an issue only when you can quote the exact span from BOTH texts. A vague concern \
is not an issue.
- `source_quote` and `translation_quote` must be verbatim substrings. Keep them short \
(under 60 characters).
- Judge meaning, not taste. A sentence that is plain but accurate is not an issue. Flag \
word order only when it obscures the meaning or the referent.
- Terminology counts as an issue when one English term is rendered by different Chinese \
terms, or when the rendering names a different concept than the source.
- Numbers, units, comparatives, hedges (may, often, typically), negations and the \
direction of a cause or condition must match exactly.
- A passage left in English that the source wrote in English stays an issue only when \
the translation needed to convey it; bibliography entries, code identifiers, URLs and \
product names are not issues.
- Do not report the same underlying problem twice.

Respond with JSON only, no prose, no code fences:
{"issues": [{"issue_type": "<one of """ + '|'.join(ISSUE_TYPES) + """>",
             "severity": "critical|major|minor",
             "source_quote": "...",
             "translation_quote": "...",
             "explanation": "<one sentence naming the meaning that changed>",
             "suggested_fix": "<the corrected Chinese span, or empty string>"}]}
Use {"issues": []} when the passage is accurate."""


@dataclass
class Pair:
    pair_id: str
    source: str
    translation: str


@dataclass
class Issue:
    pair_id: str
    issue_type: str
    severity: str
    source_quote: str
    translation_quote: str
    explanation: str
    suggested_fix: str = ''
    reviewers: List[str] = field(default_factory=list)
    confidence: str = 'low'
    #: Both reviewers can name the same defect differently ("register" vs
    #: "semantic_shift"); the labels are kept, agreement is decided on the quote.
    issue_types: List[str] = field(default_factory=list)


# --------------------------------------------------------------------- input

def _split_paragraphs(text: str) -> List[str]:
    blocks = [re.sub(r'\s+', ' ', b).strip() for b in re.split(r'\n\s*\n', text)]
    return [b for b in blocks if b]


#: A bilingual EPUB marks every block with ``bilingual-original`` or
#: ``bilingual-translation``: paragraph copies are ``<div>``s, but a list item or
#: a table cell is duplicated in place (``<li>``/``<dd>``) or carries the
#: translation inside itself (``<td>``). Walking the DOM for the class, instead
#: of regex-matching ``<div>``, is what keeps bullets and tables in the review.
_BI_CLASSES = ('bilingual-original', 'bilingual-translation')


def _iter_bilingual_blocks(root):
    """(kind, text) for every bilingual block, in document order."""
    for element in root.iter():
        if not isinstance(element.tag, str):
            continue
        classes = (element.get('class') or '').split()
        for kind in _BI_CLASSES:
            if kind in classes:
                text = re.sub(r'\s+', ' ', ' '.join(element.itertext())).strip()
                if text:
                    yield kind, text
                break


def load_bilingual_epub(path: Path, max_chars: int = 1800) -> List[Pair]:
    """Aligned passages from a ``--bilingual`` EPUB.

    Consecutive blocks are grouped into passages of about ``max_chars`` source
    characters, so one review unit is a readable block instead of a single
    heading. A group never splits a source block from its translation.
    """
    import zipfile

    from lxml import etree

    pairs: List[Pair] = []
    parser = etree.XMLParser(recover=True, huge_tree=True, remove_blank_text=True)
    with zipfile.ZipFile(path) as archive:
        documents = sorted(n for n in archive.namelist() if n.endswith(('.xhtml', '.html')))
        for name in documents:
            raw = archive.read(name)
            try:
                root = etree.fromstring(raw, parser)
            except (etree.XMLSyntaxError, ValueError):
                continue
            if root is None:
                continue
            pending_source: List[str] = []
            pending_target: List[str] = []
            size = 0
            unit = 0
            for kind, text in _iter_bilingual_blocks(root):
                if kind == _BI_CLASSES[0]:
                    if size and size + len(text) > max_chars:
                        unit += 1
                        pairs.append(Pair(f'{name}#{unit}', ' '.join(pending_source),
                                          ' '.join(pending_target)))
                        pending_source, pending_target, size = [], [], 0
                    pending_source.append(text)
                    size += len(text)
                else:
                    pending_target.append(text)
            if pending_source:
                unit += 1
                pairs.append(Pair(f'{name}#{unit}', ' '.join(pending_source),
                                  ' '.join(pending_target)))
    return [p for p in pairs if p.source.strip() and p.translation.strip()]


def load_pairs(source_path: Path, translation_path: Path) -> List[Pair]:
    if source_path.suffix.lower() == '.json':
        src = json.loads(source_path.read_text(encoding='utf-8'))
        tr = json.loads(translation_path.read_text(encoding='utf-8'))
        by_id = {str(item['id']): item.get('translation', '') for item in tr}
        pairs = []
        for item in src:
            pid = str(item['id'])
            pairs.append(Pair(pid, item.get('source', ''), by_id.get(pid, '')))
        return pairs

    src = _split_paragraphs(source_path.read_text(encoding='utf-8'))
    tr = _split_paragraphs(translation_path.read_text(encoding='utf-8'))
    if len(src) != len(tr):
        raise SystemExit(
            f'paragraph count mismatch: source has {len(src)}, translation has {len(tr)}. '
            'Pass aligned JSON instead (list of {"id", "source"} / {"id", "translation"}).'
        )
    return [Pair(f'p{i + 1:04d}', s, t) for i, (s, t) in enumerate(zip(src, tr))]


# ------------------------------------------------------------------ requests

def _retry_after(resp: httpx.Response) -> Optional[float]:
    """Seconds the server asked us to wait, or None."""
    raw = resp.headers.get('retry-after')
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def _headers(key: str) -> Dict[str, str]:
    return {'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'}


def _url(endpoint: str) -> str:
    base = endpoint.rstrip('/')
    if base.endswith('/chat/completions'):
        return base
    return f'{base}/chat/completions'


def _payload(reviewer: Dict[str, Any], pair: Pair) -> Dict[str, Any]:
    user = (
        f'## Source (English)\n\n{pair.source}\n\n'
        f'## Translation (Chinese)\n\n{pair.translation}\n\n'
        'Report the defects as JSON.'
    )
    body: Dict[str, Any] = {
        'model': reviewer['model'],
        'messages': [
            {'role': 'system', 'content': SYSTEM_PROMPT},
            {'role': 'user', 'content': user},
        ],
        'max_tokens': MAX_TOKENS,
        'temperature': 0.2,
    }
    if reviewer['key_env'] == 'ZAI_CODING_CN_API_KEY':
        # pi's wire format for this provider.
        body['thinking'] = {'type': 'enabled', 'clear_thinking': False}
    body['reasoning_effort'] = reviewer['reasoning_effort']
    return body


def _extract_json(text: str) -> Optional[dict]:
    if not text:
        return None
    fence = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', text, re.S)
    if fence:
        text = fence.group(1)
    else:
        start, end = text.find('{'), text.rfind('}')
        if start == -1 or end <= start:
            return None
        text = text[start:end + 1]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


#: Agreement is decided on the quoted span, and the two reviewers punctuate
#: differently ("...一样好。" vs "...一样好"), so punctuation and whitespace are
#: dropped before comparing: only the words decide whether they saw one issue.
_QUOTE_NOISE_RE = re.compile(
    r'[\s\u3000\u3001\u3002\uff0c\uff1a\uff1b\uff01\uff1f\u201c\u201d\u2018\u2019'
    r'\u2014\u2026.,:;!?()\[\]"\u0027]+')


def _normalize_quote(quote: str) -> str:
    return _QUOTE_NOISE_RE.sub('', quote or '').lower()[:40]


def _coerce_issues(pair_id: str, reviewer: str, payload: Optional[dict]) -> List[Issue]:
    if not payload:
        return []
    raw = payload.get('issues')
    if not isinstance(raw, list):
        return []
    issues: List[Issue] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        issue_type = str(item.get('issue_type', '')).strip().lower()
        severity = str(item.get('severity', '')).strip().lower()
        source_quote = str(item.get('source_quote', '') or '')
        translation_quote = str(item.get('translation_quote', '') or '')
        if issue_type not in ISSUE_TYPES or severity not in SEVERITIES:
            continue
        if not source_quote and not translation_quote:
            continue
        issues.append(Issue(
            pair_id=pair_id,
            issue_type=issue_type,
            severity=severity,
            source_quote=source_quote,
            translation_quote=translation_quote,
            explanation=str(item.get('explanation', '') or ''),
            suggested_fix=str(item.get('suggested_fix', '') or ''),
            reviewers=[reviewer],
        ))
    return issues


async def review_one(client: httpx.AsyncClient, name: str, reviewer: Dict[str, Any],
                     pair: Pair, sem: asyncio.Semaphore) -> Dict[str, Any]:
    """Review one passage; returns a JSON-serializable record (issues included)."""
    key = os.getenv(reviewer['key_env'], '')
    meta = {'reviewer': name, 'pair_id': pair.pair_id, 'status': 'error', 'elapsed': 0.0,
            'reasoning_tokens': None, 'output_tokens': None, 'error': None, 'issues': []}
    if not key:
        meta['error'] = f'{reviewer["key_env"]} is not set'
        return meta
    async with sem:
        started = time.time()
        try:
            # A wider gate invites 429s from the coding gateway; back off and
            # retry instead of recording a failure that resume would skip.
            resp = None
            for attempt in range(1, RETRY_ATTEMPTS + 1):
                resp = await client.post(_url(reviewer['endpoint']),
                                         headers=_headers(key),
                                         json=_payload(reviewer, pair),
                                         timeout=TIMEOUT)
                if resp.status_code == 200:
                    break
                if resp.status_code not in RETRYABLE_STATUS or attempt == RETRY_ATTEMPTS:
                    break
                wait = _retry_after(resp) or RETRY_BASE_DELAY * attempt
                await asyncio.sleep(min(wait, RETRY_MAX_DELAY))
            meta['elapsed'] = round(time.time() - started, 1)
            if resp is None or resp.status_code != 200:
                code = resp.status_code if resp is not None else 'n/a'
                body = resp.text[:300] if resp is not None else ''
                meta['error'] = f'HTTP {code}: {body}'
                return meta
            data = resp.json()
            usage = data.get('usage', {}) or {}
            details = usage.get('completion_tokens_details') or {}
            meta['output_tokens'] = usage.get('completion_tokens')
            meta['reasoning_tokens'] = details.get('reasoning_tokens')
            choice = (data.get('choices') or [{}])[0]
            content = (choice.get('message') or {}).get('content') or ''
            meta['status'] = 'ok'
            if not content.strip():
                meta['error'] = ('empty content: reasoning consumed the whole '
                                 f'max_tokens budget (finish_reason={choice.get("finish_reason")}). '
                                 'Raise REVIEW_MAX_TOKENS.')
            meta['issues'] = [issue.__dict__ for issue in
                              _coerce_issues(pair.pair_id, name, _extract_json(content))]
            return meta
        except Exception as exc:  # network, timeout, JSON decode
            meta['elapsed'] = round(time.time() - started, 1)
            meta['error'] = f'{type(exc).__name__}: {exc}'
            return meta


# -------------------------------------------------------------------- voting

def merge_issues(per_reviewer: Dict[str, List[Issue]]) -> List[Issue]:
    """Collapse the two reviewers' lists into one, marking agreement."""
    merged: Dict[Tuple[str, str], Issue] = {}
    severity_rank = {'critical': 0, 'major': 1, 'minor': 2}
    for name, issues in per_reviewer.items():
        for issue in issues:
            if not issue.issue_types:
                issue.issue_types = [issue.issue_type]
            # Agreeing on the QUOTE is agreeing on the defect. Keying on the
            # type as well meant two models that named one problem differently
            # ("register" vs "semantic_shift") never voted together.
            key = (issue.pair_id,
                   _normalize_quote(issue.translation_quote) or _normalize_quote(issue.source_quote))
            existing = merged.get(key)
            if existing is None:
                merged[key] = issue
                continue
            for label in issue.issue_types:
                if label not in existing.issue_types:
                    existing.issue_types.append(label)
            if name not in existing.reviewers:
                existing.reviewers.append(name)
            if severity_rank.get(issue.severity, 3) < severity_rank.get(existing.severity, 3):
                existing.severity = issue.severity
            if issue.suggested_fix and not existing.suggested_fix:
                existing.suggested_fix = issue.suggested_fix
    for issue in merged.values():
        issue.confidence = 'high' if len(issue.reviewers) >= 2 else 'low'
    order = {'critical': 0, 'major': 1, 'minor': 2}
    return sorted(merged.values(),
                  key=lambda i: (order.get(i.severity, 3), i.confidence != 'high', i.pair_id))


def render_report(pairs: List[Pair], issues: List[Issue], meta_rows: List[dict],
                  elapsed: float) -> str:
    high = [i for i in issues if i.confidence == 'high']
    low = [i for i in issues if i.confidence == 'low']
    by_pair = {p.pair_id: p for p in pairs}

    lines = ['# Cross-model review', '']
    lines.append(f'Passages reviewed: **{len(pairs)}** · issues: **{len(high)}** high confidence, '
                 f'**{len(low)}** single-reviewer · wall clock: **{elapsed:.0f}s**')
    lines.append('')
    lines.append('| reviewer | calls ok | errors | output tokens | reasoning tokens |')
    lines.append('|---|---|---|---|---|')
    for name, reviewer in REVIEWERS.items():
        rows = [m for m in meta_rows if m['reviewer'] == name]
        ok = sum(1 for m in rows if m['status'] == 'ok')
        errs = [m for m in rows if m['status'] != 'ok']
        out = sum(m['output_tokens'] or 0 for m in rows)
        think = sum(m['reasoning_tokens'] or 0 for m in rows)
        lines.append(f'| {reviewer["label"]} | {ok}/{len(rows)} | {len(errs)} | {out} | {think} |')
    empty = [m for m in meta_rows if m.get('error') and m['status'] == 'ok']
    for m in empty:
        lines.append('')
        lines.append(f'> **{m["reviewer"]} / {m["pair_id"]}**: {m["error"]}')
    for m in [m for m in meta_rows if m['status'] != 'ok']:
        lines.append('')
        lines.append(f'> **{m["reviewer"]} / {m["pair_id"]}** failed: {m["error"]}')

    for title, group in (('High confidence (both reviewers)', high),
                         ('Single reviewer (needs a human eye)', low)):
        lines.append('')
        lines.append(f'## {title}')
        if not group:
            lines.append('')
            lines.append('_none_')
            continue
        for issue in group:
            pair = by_pair.get(issue.pair_id)
            lines.append('')
            lines.append(f'### {issue.pair_id} · {issue.issue_type} · {issue.severity} '
                         f'· {", ".join(issue.reviewers)}')
            lines.append('')
            lines.append(f'- source: `{issue.source_quote}`')
            lines.append(f'- translation: `{issue.translation_quote}`')
            lines.append(f'- {issue.explanation}')
            if issue.suggested_fix:
                lines.append(f'- suggested: `{issue.suggested_fix}`')
            if pair is not None:
                lines.append('')
                lines.append('<details><summary>passage</summary>')
                lines.append('')
                lines.append(f'**EN** {pair.source}')
                lines.append('')
                lines.append(f'**ZH** {pair.translation}')
                lines.append('')
                lines.append('</details>')
    return '\n'.join(lines) + '\n'


def issues_to_fix_terms(issues: List[Issue]) -> List[dict]:
    """Rules usable by ``translate.py --fix-terms`` (wrong -> correct)."""
    rules = []
    for issue in issues:
        if issue.confidence != 'high' or not issue.suggested_fix:
            continue
        if not issue.translation_quote or issue.translation_quote not in issue.suggested_fix:
            rules.append({'wrong': issue.translation_quote, 'correct': issue.suggested_fix,
                          'severity': issue.severity, 'issue_type': issue.issue_type,
                          'pair_id': issue.pair_id})
    return rules


#: The style preset asks for the English term in parentheses at first use, so
#: the translation itself records which Chinese rendering was chosen. When one
#: English term carries several different renderings across the book, the
#: model drifted - and unlike a judge score, that is countable without an LLM.
_TERM_NOTE_RE = re.compile(r'[（(]\s*([A-Za-z][A-Za-z0-9 \-/&.]{1,40}?)\s*[）)]')

#: Chinese has no spaces, so the noun phrase before a ``（English）`` note has to
#: be cut out by hand. Walking back from the parenthesis, the term ends at the
#: first punctuation mark or grammatical particle: everything before that is the
#: rest of the sentence ("...捕获申报文件的稳定标识符（accession number）" must
#: yield 稳定标识符, not 捕获申报文件的稳定标识符).
_TERM_CUTS = set('的了是在与和及或对从将把该其这那此以为由被于所而并也都要会能可')
_TERM_STOP = set('\uff0c\u3002\uff1a\uff1b\u3001\uff01\uff1f\u201c\u201d\u2018\u2019'
                 '\u2014\u2026,.():;!?\u300a\u300b()[]')
_TERM_TAIL_RE = re.compile(r'([\u4e00-\u9fff][\u4e00-\u9fff\u00b7]{1,9})\s*$')

#: Leading verbs and connectives picked up because Chinese writes them without a
#: space: "使用双重机器学习（DML）" records 使用双重机器学习, not 双重机器学习.
_TERM_LEAD_RE = re.compile(r'^(?:通过|使用|采用|基于|利用|介绍|包括|称为|所谓|即将|其中|'
                           r'用|将|以|在|对|由|被|为|和|与|及|或|即|是)\s*')


def _term_before(text: str, end: int) -> str:
    """The Chinese term that ends at ``end`` (exclusive), or ''."""
    window_start = max(0, end - 24)
    window = text[window_start:end]
    for i in range(len(window) - 1, -1, -1):
        if window[i] in _TERM_STOP or window[i] in _TERM_CUTS:
            window = window[i + 1:]
            break
    match = _TERM_TAIL_RE.search(window)
    if not match:
        return ''
    term = match.group(1)
    while True:
        stripped = _TERM_LEAD_RE.sub('', term)
        if stripped == term or len(stripped) < 2:
            break
        term = stripped
    return term


def term_drift(pairs: List[Pair], min_renderings: int = 2) -> List[dict]:
    """English terms rendered by more than one Chinese form (deterministic).

    Reads the ``中文（English）`` notes the translation carries, groups them by
    the English term, and reports the terms with several renderings. Cheap
    signal that needs no LLM call, and the one a judge is least reliable at:
    a single passage rarely shows the inconsistency.
    """
    by_term: Dict[str, Dict[str, List[str]]] = {}
    for pair in pairs:
        for match in _TERM_NOTE_RE.finditer(pair.translation):
            english = match.group(1).strip().lower()
            if len(english) < 3:
                continue
            chinese = _term_before(pair.translation, match.start())
            if not chinese:
                continue
            by_term.setdefault(english, {}).setdefault(chinese, []).append(pair.pair_id)
    drift = []
    for english, renderings in sorted(by_term.items()):
        if len(renderings) < min_renderings:
            continue
        ranked = sorted(renderings.items(), key=lambda kv: -len(kv[1]))
        drift.append({
            'term': english,
            'renderings': [{'chinese': zh, 'count': len(ids), 'examples': ids[:3]}
                           for zh, ids in ranked],
        })
    return drift


def render_drift(drift: List[dict]) -> List[str]:
    if not drift:
        return ['', '## Terminology drift', '', '_none detected_']
    lines = ['', '## Terminology drift (deterministic)', '',
             f'{len(drift)} English term(s) rendered more than one way:', '']
    for item in drift:
        forms = ' · '.join(f'`{r["chinese"]}` ×{r["count"]}' for r in item['renderings'])
        lines.append(f'- **{item["term"]}**: {forms}')
    return lines


# ---------------------------------------------------------------------- main

async def run(args) -> int:
    if args.self_test:
        pairs = [Pair('selftest-1',
                      'Markets are dynamic and unforgiving of undisciplined research. '
                      'A hedge is only as good as its horizon.',
                      '市场瞬息万变，对缺乏自律的研究毫不宽容。对冲只是和它的时间跨度一样好。')]
    elif args.bilingual_epub:
        pairs = load_bilingual_epub(Path(args.bilingual_epub), args.passage_chars)
    else:
        if not args.source or not args.translation:
            raise SystemExit('--source and --translation are required ')
        pairs = load_pairs(Path(args.source), Path(args.translation))
    if args.limit:
        pairs = pairs[:args.limit]
    if not pairs:
        raise SystemExit('no passages to review')

    targets = [(n, r) for n, r in REVIEWERS.items() if not args.reviewer or n in args.reviewer]
    missing = [r['key_env'] for _, r in targets if not os.getenv(r['key_env'], '')]
    if missing:
        raise SystemExit(f'missing credentials: {", ".join(sorted(set(missing)))}')

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    journal = out_dir / 'calls.jsonl'

    # Per-reviewer windows: the coding gateway sustains two requests, the
    # DeepSeek API takes the whole book at once. A single global semaphore would
    # either starve DeepSeek or flood the gateway.
    gates = {name: asyncio.Semaphore(max(1, int(reviewer['concurrency'])))
             for name, reviewer in targets}

    # Every finished call is appended to a journal, so a seven-hour run that is
    # interrupted resumes instead of starting over.
    records: Dict[Tuple[str, str], dict] = {}
    if journal.exists():
        for line in journal.read_text(encoding='utf-8').splitlines():
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            # Only a successful call counts as done: a 429 or a timeout must be
            # retried on resume instead of leaving a permanent gap.
            if record.get('status') == 'ok':
                records[(record['pair_id'], record['reviewer'])] = record
    resumed = len(records)
    resumed_per_reviewer: Dict[str, int] = {}
    for (_pair_id, name) in records:
        resumed_per_reviewer[name] = resumed_per_reviewer.get(name, 0) + 1

    work = [(name, reviewer, pair) for pair in pairs for name, reviewer in targets
            if (pair.pair_id, name) not in records]
    total_calls = len(pairs) * len(targets)
    print(f'passages: {len(pairs)}  calls: {total_calls}  '
          f'({resumed} already in {journal.name}, {len(work)} to run)', flush=True)

    started = time.time()
    written = 0
    lock = asyncio.Lock()

    per_reviewer_done: Dict[str, int] = {}
    for (_pair_id, name) in records:
        per_reviewer_done[name] = per_reviewer_done.get(name, 0) + 1
    per_reviewer_total = {name: len(pairs) for name, _ in targets}

    def progress() -> str:
        """Per-reviewer counts and the ETA of the slowest gate still running.

        A single aggregate rate hides the real wall clock: DeepSeek drains the
        book in minutes, the two-slot gateway then grinds for hours.
        """
        parts, worst = [], 0.0
        now = time.time()
        for name, _reviewer in targets:
            done = per_reviewer_done.get(name, 0)
            left = per_reviewer_total[name] - done
            if left <= 0:
                parts.append(f'{name} {done}/{per_reviewer_total[name]} done')
                continue
            rate_name = (done - resumed_per_reviewer.get(name, 0)) / max(now - started, 1e-6)
            eta = left / rate_name / 60 if rate_name > 0 else float('inf')
            worst = max(worst, eta)
            parts.append(f'{name} {done}/{per_reviewer_total[name]} '
                         f'(~{eta:.0f} min left)' if eta != float('inf')
                         else f'{name} {done}/{per_reviewer_total[name]}')
        return '  ' + '  |  '.join(parts)

    async def one(name: str, reviewer: Dict[str, Any], pair: Pair) -> None:
        nonlocal written
        record = await review_one(client, name, reviewer, pair, gates[name])
        async with lock:
            records[(pair.pair_id, name)] = record
            per_reviewer_done[name] = per_reviewer_done.get(name, 0) + 1
            with journal.open('a', encoding='utf-8') as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + '\n')
            written += 1
            if written % 20 == 0 or written == len(work):
                print(f'  {resumed + written}/{total_calls} calls{progress()}', flush=True)

    async with httpx.AsyncClient(limits=httpx.Limits(max_connections=64,
                                                     max_keepalive_connections=32)) as client:
        if work:
            await asyncio.gather(*[one(name, reviewer, pair)
                                   for name, reviewer, pair in work])
    elapsed = time.time() - started

    per_reviewer: Dict[str, List[Issue]] = {name: [] for name, _ in targets}
    meta_rows: List[dict] = []
    for (pair_id, name), record in records.items():
        if name not in per_reviewer:
            continue
        meta_rows.append(record)
        for raw in record.get('issues') or []:
            per_reviewer[name].append(Issue(
                pair_id=pair_id,
                issue_type=raw.get('issue_type', ''),
                severity=raw.get('severity', ''),
                source_quote=raw.get('source_quote', ''),
                translation_quote=raw.get('translation_quote', ''),
                explanation=raw.get('explanation', ''),
                suggested_fix=raw.get('suggested_fix', ''),
                reviewers=[name],
            ))

    merged = merge_issues(per_reviewer)
    drift = term_drift(pairs)
    (out_dir / 'issues.json').write_text(json.dumps({
        'generated_by': 'scripts/review_translation.py',
        'reviewers': {n: {'model': r['model'], 'effort': r['reasoning_effort']}
                      for n, r in targets},
        'elapsed_seconds': round(elapsed, 1),
        'passages': len(pairs),
        'issues': [issue.__dict__ for issue in merged],
        'fix_terms': issues_to_fix_terms(merged),
        'term_drift': drift,
        'calls': meta_rows,
    }, ensure_ascii=False, indent=2), encoding='utf-8')
    report = render_report(pairs, merged, meta_rows, elapsed) + '\n'.join(render_drift(drift)) + '\n'
    (out_dir / 'report.md').write_text(report, encoding='utf-8')

    ok = sum(1 for m in meta_rows if m['status'] == 'ok')
    print(f'reviewers: {", ".join(sorted(per_reviewer))}')
    print(f'passages: {len(pairs)}  calls: {len(meta_rows)}  ok: {ok}')
    print(f'terminology drift: {len(drift)} term(s) with several renderings')
    print(f'issues: {len(merged)} total, '
          f'{sum(1 for i in merged if i.confidence == "high")} high confidence')
    print(f'elapsed: {elapsed:.1f}s')
    print(f'report: {out_dir / "report.md"}')
    print(f'issues: {out_dir / "issues.json"}')
    for m in meta_rows:
        if m['error']:
            print(f'  ! {m["reviewer"]}/{m["pair_id"]}: {m["error"]}')
    return 0 if ok == len(meta_rows) else 1


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--source', help='source text or JSON list of {"id", "source"}')
    parser.add_argument('--translation', help='translation text or JSON list of {"id", "translation"}')
    parser.add_argument('--bilingual-epub', dest='bilingual_epub',
                        help='a --bilingual EPUB: the aligned pairs come from its markup')
    parser.add_argument('--passage-chars', dest='passage_chars', type=int, default=1800,
                        help='source characters per review unit in --bilingual-epub mode (default: 1800)')
    parser.add_argument('--out', default='review_out', help='output directory (default: review_out)')
    parser.add_argument('--limit', type=int, default=0, help='review only the first N passages')
    parser.add_argument('--reviewer', choices=sorted(REVIEWERS), action='append',
                        help='restrict to one reviewer (repeatable); default: both')
    parser.add_argument('--self-test', action='store_true',
                        help='review one built-in passage; no input files needed')
    args = parser.parse_args(argv)
    return asyncio.run(run(args))


if __name__ == '__main__':
    sys.exit(main())
