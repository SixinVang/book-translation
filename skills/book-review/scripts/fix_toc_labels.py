#!/usr/bin/env python3
"""Translate the TOC labels a bilingual EPUB left in the source language.

The in-book table of contents is one `<li><a>` per entry, 827 of them in a big
technical book. The translation pass returns them unchanged (a chunk made almost
entirely of link markup is treated as structure, not prose), so a bilingual
edition ends up with a Chinese body and an English contents page.

This script does the one thing that fixes it without re-translating the book:
collect the label texts that are still source-language, translate them in large
batches with a fast model at full concurrency, and write them back into the
translation copies only (the source copies stay untouched - that is the point of
a bilingual edition).

Usage:
    python scripts/fix_toc_labels.py -i book.epub -o book.tocfix.epub
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import shutil
import sys
import tempfile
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

XHTML_NS = 'http://www.w3.org/1999/xhtml'
CJK_RE = re.compile(r'[\u4e00-\u9fff]')
#: A label is worth translating when it holds words and no Chinese. URLs, code
#: identifiers and file names are structure: translated, they become unusable.
CODE_LIKE_RE = re.compile(r'(://|^[\w./-]+\.(?:py|ipynb|json|csv|parquet)$|^[\w-]+_[a-z0-9_]+$)')

BATCH = int(os.getenv('TOC_BATCH', '80'))
CONCURRENCY = int(os.getenv('TOC_CONCURRENCY', '16'))
MODEL = os.getenv('TOC_MODEL', 'deepseek-flash')
ENDPOINT = os.getenv('TOC_ENDPOINT', 'https://api.deepseek.com')
MAX_TOKENS = int(os.getenv('TOC_MAX_TOKENS', '16000'))

SYSTEM = '''You translate the table-of-contents labels of an English technical book \
about machine learning for trading into Simplified Chinese.

Rules:
- Translate every label. Keep section numbers ("17.3", "Chapter 5") as they are.
- Keep code identifiers, file names, model names and acronyms (GBM, DQN, SHAP,
  ETF, 8-K) in their original form.
- Use the established Chinese term for the field; do not invent new terms.
- Reply with a JSON object mapping the input index (as a string) to the
  translation. No prose, no code fences: {"0": "...", "1": "..."}'''


def _labels_in(root) -> List[Tuple[object, str]]:
    """(element whose text is the label, its current text) for translation copies."""
    found: List[Tuple[object, str]] = []
    for block in root.iter():
        if not isinstance(block.tag, str):
            continue
        if 'bilingual-translation' not in (block.get('class') or ''):
            continue
        anchors = [c for c in block.iter() if isinstance(c.tag, str)
                   and c.tag.split('}')[-1].lower() == 'a']
        target = anchors[0] if anchors else block
        text = ' '.join(''.join(target.itertext()).split())
        if text:
            found.append((target, text))
    return found


def _wants_translation(text: str) -> bool:
    if not text or CJK_RE.search(text):
        return False
    if not re.search(r'[A-Za-z]{2,}', text):
        return False
    return not CODE_LIKE_RE.search(text.strip())


def _url(endpoint: str) -> str:
    base = endpoint.rstrip('/')
    return base if base.endswith('/chat/completions') else f'{base}/chat/completions'


async def _translate_batch(client: httpx.AsyncClient, key: str,
                           labels: List[str]) -> Dict[str, str]:
    numbered = '\n'.join(f'{i}\t{label}' for i, label in enumerate(labels))
    body = {
        'model': MODEL,
        'messages': [{'role': 'system', 'content': SYSTEM},
                     {'role': 'user', 'content': numbered}],
        'max_tokens': MAX_TOKENS,
        'temperature': 0.2,
        'thinking': {'type': 'disabled'},
    }
    resp = await client.post(_url(ENDPOINT), json=body,
                             headers={'Authorization': f'Bearer {key}'}, timeout=300)
    resp.raise_for_status()
    content = (resp.json()['choices'][0]['message'].get('content') or '')
    fence = re.search(r'```(?:json)?\s*(\{.*\})\s*```', content, re.S)
    if fence:
        content = fence.group(1)
    else:
        start, end = content.find('{'), content.rfind('}')
        content = content[start:end + 1] if start != -1 and end > start else '{}'
    try:
        return {str(k): str(v) for k, v in json.loads(content).items()}
    except json.JSONDecodeError:
        return {}


async def run(args) -> int:
    key = os.getenv('DEEPSEEK_API_KEY', '')
    if not key:
        raise SystemExit('DEEPSEEK_API_KEY is missing from .env')

    src = Path(args.input)
    with zipfile.ZipFile(src) as archive:
        names = archive.namelist()
        payload = {n: archive.read(n) for n in names}

    parser = etree.XMLParser(recover=True, huge_tree=True, remove_blank_text=False)
    docs: Dict[str, object] = {}
    todo: List[str] = []
    for name in names:
        if not name.endswith(('.xhtml', '.html')):
            continue
        try:
            root = etree.fromstring(payload[name], parser)
        except (etree.XMLSyntaxError, ValueError):
            continue
        if root is None:
            continue
        labels = [text for _el, text in _labels_in(root) if _wants_translation(text)]
        if not labels:
            continue
        docs[name] = root
        todo.extend(labels)

    unique = sorted(set(todo))
    print(f'documents with labels: {len(docs)}  labels: {len(todo)}  unique: {len(unique)}')
    if not unique:
        print('nothing to translate')
        return 0

    batches = [unique[i:i + BATCH] for i in range(0, len(unique), BATCH)]
    sem = asyncio.Semaphore(max(1, CONCURRENCY))
    results: Dict[str, str] = {}

    async with httpx.AsyncClient(limits=httpx.Limits(max_connections=max(8, CONCURRENCY * 2),
                                                     max_keepalive_connections=32)) as client:
        async def one(batch: List[str]) -> None:
            async with sem:
                for attempt in range(3):
                    try:
                        mapping = await _translate_batch(client, key, batch)
                    except Exception as exc:  # noqa: BLE001 - retried, then reported
                        print(f'  batch failed ({type(exc).__name__}), retry {attempt + 1}')
                        await asyncio.sleep(2 * (attempt + 1))
                        continue
                    for index, label in enumerate(batch):
                        value = mapping.get(str(index), '').strip()
                        if value:
                            results[label] = value
                    return

        await asyncio.gather(*[one(b) for b in batches])

    print(f'translated: {len(results)}/{len(unique)} unique labels '
          f'({len(results) / len(unique):.0%})')

    replaced = 0
    for name, root in docs.items():
        changed = False
        for target, text in _labels_in(root):
            value = results.get(text)
            if not value:
                continue
            for child in list(target):
                if not isinstance(child.tag, str):
                    target.remove(child)
            target.text = value
            replaced += 1
            changed = True
        if changed:
            payload[name] = etree.tostring(root, encoding='utf-8', xml_declaration=True)
    print(f'elements replaced: {replaced}')

    out = Path(args.output)
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name in names:
            # mimetype must stay first and uncompressed or strict readers refuse
            # the file (OCF requires exactly that).
            if name == 'mimetype':
                archive.writestr(zipfile.ZipInfo('mimetype'), payload[name],
                                 compress_type=zipfile.ZIP_STORED)
                continue
            archive.writestr(name, payload[name])
    print(f'written: {out}')
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('-i', '--input', required=True)
    parser.add_argument('-o', '--output', required=True)
    args = parser.parse_args(argv)
    return asyncio.run(run(args))


if __name__ == '__main__':
    sys.exit(main())
