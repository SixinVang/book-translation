#!/usr/bin/env python3
"""Fill untranslated blocks in the bilingual EPUB.

The translation run left 840 of 11,029 blocks in English (the engine retried a
chunk once when it saw leftover English, then kept the source). This pass finds
those blocks, translates them with the same glossary and style file, and writes
the Chinese back into the corresponding `bilingual-translation` div.

Inline tags inside a block are replaced by `[[n]]` sentinels before the call and
restored afterwards, so `<code>`, `<em>` and links survive byte for byte. A block
whose sentinels do not come back is reported and left untouched.

Usage:
    python3 skills/book-refine/scripts/fill_gaps.py --dry-run          # count and dump the work
    python3 skills/book-refine/scripts/fill_gaps.py                    # translate and rewrite
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import zipfile
from pathlib import Path

import httpx
from lxml import etree
from dotenv import load_dotenv

import os

def _book_root() -> Path:
    env = os.environ.get("BOOK_ROOT")
    if env:
        return Path(env)
    cwd = Path.cwd()
    if (cwd / "src").is_dir():
        return cwd
    sys.exit("BOOK_ROOT is not set (export BOOK_ROOT=work/<slug>, or run from the book workspace)")


ROOT = _book_root()
WORK = ROOT
EPUB = Path(os.environ.get("BOOK_INPUT_EPUB")
            or os.environ.get("BOOK_ZH_EPUB")
            or str(WORK / "src" / "book.zh-bilingual.restored.epub"))
OUT = Path(os.environ.get("BOOK_FILLED_EPUB", str(WORK / "src" / "book.zh-bilingual.filled.epub")))
GLOSSARY = Path(os.environ.get("BOOK_GLOSSARY", str(WORK / "glossary" / "glossary.json")))
STYLE = Path(os.environ.get("BOOK_STYLE", str(WORK / "glossary" / "style.yaml")))
_ENV_FILE = Path(os.environ.get("BOOK_ENV_FILE", str(Path(__file__).resolve().parents[3] / "engine" / "TranslateBooksWithLLMs" / ".env")))
if _ENV_FILE.exists():
    load_dotenv(_ENV_FILE)

NS = "http://www.w3.org/1999/xhtml"
TREES: dict[str, "etree._Element"] = {}
CJK = re.compile(r"[\u4e00-\u9fff]")
WORD = re.compile(r"[A-Za-z]{2,}")
TAG = re.compile(r"<[^>]+>")
SENTINEL = re.compile(r"\[\[(\d+)\]\]")

SYSTEM = """You translate an English technical book into Simplified Chinese.

Rules:
- Output ONLY the translation, nothing else. No preamble, no explanation.
- Keep every [[n]] marker exactly as it is, in the same order. They stand for code
  fragments, option names, file paths and links; the Chinese must read around them.
- Never translate a command, option, path, hostname, device name, environment
  variable, error string or log line.
- Use the glossary's fixed Chinese term for every component and concept.
- Rebuild the sentence in Chinese order; split long relative clauses.
- Preserve every number, unit, default value and hedge exactly.
"""


def glossary_block() -> str:
    if not GLOSSARY.exists():
        return ""
    data = json.loads(GLOSSARY.read_text(encoding="utf-8"))
    rows = [f"  - {t['source']} -> {t['target']}" for t in data.get("terms", [])]
    return "# GLOSSARY - REQUIRED TRANSLATIONS\n\n" + "\n".join(rows)


def style_block() -> str:
    if not STYLE.exists():
        return ""
    import yaml

    data = yaml.safe_load(STYLE.read_text(encoding="utf-8"))
    return data.get("translation", "")


def protect(html: str) -> tuple[str, list[str]]:
    """Replace every tag with [[n]]; return the plain text and the tag list."""
    tags: list[str] = []

    def repl(m):
        tags.append(m.group(0))
        return f"[[{len(tags) - 1}]]"

    return TAG.sub(repl, html), tags


def untranslated(div) -> bool:
    text = "".join(div.itertext()).strip()
    if len(WORD.findall(text)) <= 6:
        return False
    # A code listing is supposed to stay English: never send it to the model.
    for child in div.iter():
        if etree.QName(child).localname == "pre":
            return False
    if len(CJK.findall(text)) / max(1, len(text)) >= 0.02:
        return False
    # Shell-heavy fragments (a table of options, a path list) stay as they are.
    stripped = TAG.sub("", text)
    if stripped.count("--") >= 2 and not re.search(r"[a-z]{4,} [a-z]{4,} [a-z]{4,}", stripped):
        return False
    return True


def collect_raw() -> list[dict]:
    """Blocks with no bilingual wrapper at all (the chunk kept its English)."""
    jobs = []
    with zipfile.ZipFile(EPUB) as z:
        for name in z.namelist():
            if not name.endswith((".html", ".xhtml")) or name.endswith("ix01.html"):
                continue
            root = etree.fromstring(z.read(name))
            body = root.find(f"{{{NS}}}body")
            if body is None:
                continue
            for el in body.iter():
                if etree.QName(el).localname not in ("p", "h1", "h2", "h3", "h4"):
                    continue
                ancestor = el.getparent()
                inside = False
                while ancestor is not None:
                    if ancestor.get("class") in ("bilingual-original", "bilingual-translation"):
                        inside = True
                        break
                    ancestor = ancestor.getparent()
                if inside:
                    continue
                text = "".join(el.itertext()).strip()
                if len(WORD.findall(text)) < 8 or CJK.search(text):
                    continue
                inner = (el.text or "") + "".join(
                    etree.tostring(k, encoding="unicode") for k in el)
                jobs.append({"file": name, "el": el, "html": inner, "raw": True,
                             "tag": etree.QName(el).localname})
    return jobs


def collect_nested() -> list[dict]:
    """English prose inside a translation wrapper whose pair is structural
    (a whole <div class=section> sits inside one bilingual-original)."""
    jobs = []
    with zipfile.ZipFile(EPUB) as z:
        for name in z.namelist():
            if not name.endswith((".html", ".xhtml")) or name.endswith("ix01.html"):
                continue
            root = etree.fromstring(z.read(name))
            TREES[name] = root
            body = root.find(f"{{{NS}}}body")
            if body is None:
                continue
            for tr in body.iter():
                if tr.get("class") != "bilingual-translation":
                    continue
                orig = tr.getprevious()
                if orig is None or orig.get("class") != "bilingual-original":
                    continue

                def key(el):
                    for sub in el.iter():
                        if etree.QName(sub).localname == "a" and sub.get("id"):
                            return sub.get("id")
                    return None

                candidates = {}
                for el in orig.iter():
                    if etree.QName(el).localname in ("p", "h1", "h2", "h3", "h4"):
                        k = key(el)
                        if k:
                            candidates[k] = el
                for el in tr.iter():
                    ln = etree.QName(el).localname
                    if ln not in ("p", "h1", "h2", "h3", "h4"):
                        continue
                    if any(etree.QName(c).localname == "pre" for c in el.iter()):
                        continue
                    text = "".join(el.itertext()).strip()
                    if len(WORD.findall(text)) < 8 or CJK.search(text):
                        continue
                    inner = (el.text or "") + "".join(
                        etree.tostring(c, encoding="unicode") for c in el)
                    jobs.append({"file": name, "el": el, "html": inner, "nested": True})
    return jobs


def collect() -> list[dict]:
    jobs = []
    with zipfile.ZipFile(EPUB) as z:
        for name in z.namelist():
            if not name.endswith((".html", ".xhtml")):
                continue
            root = etree.fromstring(z.read(name))
            body = root.find(f"{{{NS}}}body")
            if body is None:
                continue
            for idx, el in enumerate(body.iter()):
                if el.get("class") != "bilingual-translation":
                    continue
                prev = el.getprevious()
                if prev is None or prev.get("class") != "bilingual-original":
                    continue
                source = prev
                src_text = "".join(source.itertext()).strip()
                if len(WORD.findall(src_text)) < 6:
                    continue
                if any(etree.QName(c).localname == "pre" for c in source.iter()):
                    continue
                dst_text = "".join(el.itertext()).strip()
                if len(CJK.findall(dst_text)) >= 2:
                    continue
                inner = (source.text or "") + "".join(
                    etree.tostring(k, encoding="unicode") for k in source)
                if not inner.strip():
                    continue
                jobs.append({"file": name, "index": idx, "html": inner, "el": el})
    return jobs


async def translate_one(client, sem, job, prompt_system, prompt_style, model):
    text, tags = protect(job["html"])
    user = f"{prompt_style}\n\n# SOURCE\n\n{text}\n"
    async with sem:
        for attempt in range(3):
            try:
                r = await client.post(
                    "https://api.deepseek.com/chat/completions",
                    headers={"Authorization": f"Bearer {os.environ['DEEPSEEK_API_KEY']}"},
                    json={
                        "model": model,
                        "messages": [
                            {"role": "system", "content": prompt_system},
                            {"role": "user", "content": user},
                        ],
                        "reasoning_effort": "high",
                        "temperature": 0.3,
                    },
                    timeout=300,
                )
                r.raise_for_status()
                out = r.json()["choices"][0]["message"]["content"].strip()
                if set(SENTINEL.findall(out)) != set(str(i) for i in range(len(tags))):
                    job["error"] = "sentinel mismatch"
                    continue
                html = out
                for i, tag in enumerate(tags):
                    html = html.replace(f"[[{i}]]", tag)
                job["result"] = html
                job["error"] = None
                return job
            except Exception as exc:  # noqa: BLE001
                job["error"] = str(exc)[:120]
                await asyncio.sleep(2 + attempt * 3)
    return job


async def run(limit: int, concurrency: int, model: str) -> int:
    jobs = collect() + collect_nested()
    print(f"untranslated blocks: {len(jobs)}")
    if limit:
        jobs = jobs[:limit]
    if not jobs:
        return 0
    if ENV_DRY:
        for j in jobs[:5]:
            print(j["file"], j.get("index", "-"), repr(j["html"][:120]))
        return 0
    system, style = SYSTEM, style_block()
    sem = asyncio.Semaphore(concurrency)
    async with httpx.AsyncClient(limits=httpx.Limits(max_connections=concurrency)) as client:
        done = 0
        failed = 0
        results = []
        for fut in asyncio.as_completed([
                translate_one(client, sem, j, system, style, model) for j in jobs]):
            job = await fut
            done += 1
            if job.get("result"):
                results.append(job)
            else:
                failed += 1
            if done % 25 == 0 or done == len(jobs):
                print(f"  {done}/{len(jobs)} done, {failed} failed", flush=True)

    # write the Chinese back into the EPUB
    by_file: dict[str, list[dict]] = {}
    for job in results:
        by_file.setdefault(job["file"], []).append(job)
    with zipfile.ZipFile(EPUB) as zin:
        infos = {i.filename: i for i in zin.infolist()}
        payload = {n: zin.read(n) for n in zin.namelist()}
    for name, filejobs in by_file.items():
        root = TREES.get(name)
        if root is None:
            continue
        body = root.find(f"{{{NS}}}body")
        nested = [j for j in filejobs if j.get("nested")]
        if nested:
            # locate by matching the original element text, then rewrite it
            for job in nested:
                el = job["el"]
                for child in list(el):
                    el.remove(child)
                el.text = ""
                frag = etree.fromstring(f'<div xmlns="{NS}">{job["result"]}</div>')
                el.text = frag.text
                for child in list(frag):
                    el.append(child)
        filejobs = [j for j in filejobs if not j.get("nested")]
        elements = list(body.iter())
        for job in filejobs:
            el = elements[job["index"]]
            for child in list(el):
                el.remove(child)
            el.text = ""
            frag = etree.fromstring(
                f'<div xmlns="{NS}" class="bilingual-translation">{job["result"]}</div>')
            el.text = frag.text
            for child in list(frag):
                el.append(child)
        payload[name] = etree.tostring(root, encoding="utf-8", xml_declaration=True)
    with zipfile.ZipFile(OUT, "w") as zout:
        for name in payload:
            info = zipfile.ZipInfo(name, date_time=infos[name].date_time)
            info.compress_type = infos[name].compress_type
            info.external_attr = infos[name].external_attr
            zout.writestr(info, payload[name])
    print(f"wrote {OUT}  ({len(results)} blocks filled, {failed} failed)")
    return 0 if not failed else 1


ENV_DRY = False

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--concurrency", type=int, default=32)
    ap.add_argument("--model", default="deepseek-flash")
    ap.add_argument("-i", "--input", default=str(EPUB))
    ap.add_argument("-o", "--output", default=str(OUT))
    ap.add_argument("--glossary", default=str(GLOSSARY))
    ap.add_argument("--style", default=str(STYLE))
    ap.add_argument("--env-file", default=str(_ENV_FILE))
    ap.add_argument("--system-file", default=None)
    args = ap.parse_args()
    EPUB, OUT, GLOSSARY, STYLE = Path(args.input), Path(args.output), Path(args.glossary), Path(args.style)
    _ef = Path(args.env_file)
    if _ef.exists():
        load_dotenv(_ef)
    if args.system_file:
        SYSTEM = Path(args.system_file).read_text(encoding="utf-8")
    ENV_DRY = args.dry_run
    raise SystemExit(asyncio.run(run(args.limit, args.concurrency, args.model)))
