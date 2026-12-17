#!/usr/bin/env python3
"""Ensure every book in inputs/ has a translation-preference YAML.

Re-entrant: existing YAML files are never modified. For each book file that has
no sibling `<book-file>.yaml`, this script reads the title, preface and TOC
(EPUB: OPF metadata + first XHTML pages; PDF: first pages via pdftotext; MD:
first lines) and writes an auto-filled YAML with `requirements` (pipeline
contract) and `preferences` (inferred, user-editable).

Usage:
    python3 skills/pre-translation/scripts/pre_translation.py [--json] [--dry-run]
Exit code 0 = all books ready (YAML present), 1 = some YAML invalid.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
INPUTS = REPO / "inputs"
BOOK_EXTS = {".epub", ".pdf", ".docx", ".md", ".txt", ".srt", ".fb2", ".mobi", ".azw3"}

DOMAINS = {
    "quantitative-finance": ["trading", "market", "portfolio", "alpha", "sharpe", "backtest",
                             "order book", "liquidity", "strategy", "probability", "expected value",
                             "bid", "offer", "volatility", "quant", "hedge"],
    "machine-learning": ["neural", "model", "training", "gradient", "transformer", "regression",
                         "classification", "dataset", "embedding", "machine learning", "deep learning"],
    "systems-operations": ["kernel", "file system", "lustre", "server", "client", "command",
                           "cluster", "daemon", "configure", "mount", "rpc", "network"],
    "mathematics": ["theorem", "proof", "lemma", "matrix", "vector", "integral", "derivative",
                    "algebra", "topology", "equation"],
    "programming": ["function", "class", "compiler", "algorithm", "runtime", "library", "api",
                    "source code", "variable", "module"],
}
DOMAIN_ZH = {
    "quantitative-finance": "量化金融/交易",
    "machine-learning": "机器学习",
    "systems-operations": "系统与运维手册",
    "mathematics": "数学",
    "programming": "编程与软件工程",
    "general-technical": "通用技术",
}

REQUIRED_KEYS = ["schema", "book", "slug", "requirements"]


def slugify(book_path: Path) -> str:
    """Same algorithm as bin/bt.py slug (kept in sync; deterministic)."""
    stem = book_path.stem
    ascii_stem = re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-")
    ascii_stem = re.sub(r"-{2,}", "-", ascii_stem)[:40].strip("-")
    raw = f"{book_path.resolve()}|{book_path.stat().st_size}".encode()
    h = hashlib.sha256(raw).hexdigest()[:8]
    return f"{ascii_stem}-{h}" if ascii_stem else f"book-{h}"


def strip_html(text: str) -> str:
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"&[a-z#0-9]+;", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def epub_meta(path: Path) -> dict:
    out = {"title": path.stem, "author": "", "language": "", "chapters": 0,
           "words": 0, "already_bilingual": False, "toc": [], "sample": ""}
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            text_docs: list[str] = []
            words = 0
            bilingual = False
            title = None
            for n in names:
                if not n.endswith((".xhtml", ".html", ".htm", ".xml")):
                    continue
                try:
                    raw = z.read(n).decode("utf-8", "ignore")
                except Exception:  # noqa: BLE001
                    continue
                if "bilingual-translation" in raw or "bilingual-original" in raw:
                    bilingual = True
                if n.endswith(".opf") and title is None:
                    m = re.search(r"<dc:title[^>]*>(.*?)</dc:title>", raw, re.S)
                    if m:
                        title = strip_html(m.group(1))
                    m = re.search(r"<dc:creator[^>]*>(.*?)</dc:creator>", raw, re.S)
                    if m:
                        out["author"] = strip_html(m.group(1))
                    m = re.search(r"<dc:language[^>]*>(.*?)</dc:language>", raw, re.S)
                    if m:
                        out["language"] = strip_html(m.group(1))
                    out["chapters"] = len(re.findall(r"<itemref\b", raw))
                if n.endswith((".xhtml", ".html", ".htm")):
                    txt = strip_html(raw)
                    words += len(txt.split())
                    if len(text_docs) < 4 and len(txt) > 80:
                        text_docs.append(txt)
                    for m in re.finditer(r"<h[12][^>]*>(.*?)</h[12]>", raw, re.S):
                        t = strip_html(m.group(1))
                        if t and len(t) < 120:
                            out["toc"].append(t)
                    for m in re.finditer(r"<title[^>]*>(.*?)</title>", raw, re.S):
                        t = strip_html(m.group(1))
                        if t:
                            out["toc"].append(t)
            if title:
                out["title"] = title
            out["words"] = words
            out["already_bilingual"] = bilingual
            out["toc"] = list(dict.fromkeys(out["toc"]))[:30]
            out["sample"] = " ".join(text_docs)[:6000]
    except Exception as exc:  # noqa: BLE001
        out["error"] = str(exc)
    return out


def pdf_meta(path: Path) -> dict:
    out = {"title": path.stem, "author": "", "language": "", "chapters": 0,
           "words": 0, "already_bilingual": False, "toc": [], "sample": ""}
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        try:
            r = subprocess.run([pdftotext, "-f", "1", "-l", "4", str(path), "-"],
                               capture_output=True, text=True, timeout=30)
            txt = re.sub(r"\s+", " ", r.stdout)
            out["sample"] = txt[:6000]
            out["words"] = len(txt.split())
            first = [l.strip() for l in r.stdout.splitlines() if l.strip()]
            if first:
                out["title"] = first[0][:120]
            out["toc"] = [l.strip()[:120] for l in first[:20]]
        except Exception:  # noqa: BLE001
            pass
    return out


def md_meta(path: Path) -> dict:
    try:
        txt = path.read_text(encoding="utf-8", errors="ignore")[:20000]
    except Exception:  # noqa: BLE001
        txt = ""
    m = re.search(r"^#\s+(.+)$", txt, re.M)
    return {"title": (m.group(1).strip() if m else path.stem), "author": "",
            "language": "", "chapters": len(re.findall(r"^#{1,2}\s", txt, re.M)),
            "words": len(txt.split()), "already_bilingual": False,
            "toc": re.findall(r"^#{1,2}\s+(.+)$", txt, re.M)[:20],
            "sample": txt[:6000]}


def detect_domain(sample: str) -> tuple[str, dict]:
    low = sample.lower()
    scores = {}
    for dom, kws in DOMAINS.items():
        s = sum(low.count(k) for k in kws)
        if s:
            scores[dom] = s
    if not scores:
        return "general-technical", scores
    return max(scores.items(), key=lambda kv: kv[1])[0], scores


def guess_language(sample: str, epub: dict) -> str:
    lang = (epub.get("language") or "").lower()
    if lang.startswith("zh"):
        return "zh"
    if lang[:2].isalpha() and len(lang) >= 2:
        return lang.split("-")[0]
    cjk = len(re.findall(r"[\u4e00-\u9fff]", sample))
    return "zh" if cjk > len(sample) * 0.2 else "en"


def build_yaml(book: Path, meta: dict) -> tuple[str, dict]:
    domain, scores = detect_domain(meta.get("sample", ""))
    src_lang = guess_language(meta.get("sample", ""), meta)
    slug = slugify(book)
    outputs = ["bilingual_pdf", "monolingual_pdf"]
    if meta.get("format", book.suffix.lstrip(".")) == "epub":
        outputs.append("bilingual_epub")
    now = _dt.datetime.now().astimezone().isoformat(timespec="seconds")
    pref = {
        "domain": domain,
        "register": "technical" if domain != "general-technical" else "neutral",
        "style_preset": "zh_technical_natural_order.yaml",
        "glossary": "auto",
        "max_tokens_per_chunk": 800,
        "parallel": 64,
        "toc_depth": 2,
        "relayout_style": "house-v1",
    }
    lines = [
        "schema: book-translation/v1",
        f"book: {book.name}",
        f"slug: {slug}",
        f"format: {meta.get('format', book.suffix.lstrip('.'))}",
        "detected:",
        f"  title: {json.dumps(meta.get('title', book.stem), ensure_ascii=False)}",
        f"  author: {json.dumps(meta.get('author', ''), ensure_ascii=False)}",
        f"  source_language: {src_lang}",
        f"  chapters: {meta.get('chapters', 0)}",
        f"  words: {meta.get('words', 0)}",
        f"  already_bilingual: {'true' if meta.get('already_bilingual') else 'false'}",
        "requirements:",
        "  target_language: zh",
        f"  outputs: [{', '.join(outputs)}]",
        "  stages:",
        "    translate: true",
        "    review: true",
        "    relayout: true",
        "  models:",
        "    translate: deepseek-flash",
        "    review: deepseek-flash",
        "    review_reasoning_effort: high",
        "preferences:",
    ]
    for k, v in pref.items():
        lines.append(f"  {k}: {v if isinstance(v, (int, bool)) else v}")
    lines += [
        "review_status:",
        "  auto_filled: true",
        "  user_reviewed: false",
        f"  filled_at: {now}",
        "notes:",
        "  - 自动填写自：书名/作者/语言元数据、前言与首章文本样本、目录",
        f"  - 领域识别：{DOMAIN_ZH.get(domain, domain)}（命中分数 {json.dumps(scores, ensure_ascii=False)}）",
        "  - 请检查 target_language、outputs、glossary、style_preset 等；改完可将 user_reviewed 设为 true",
    ]
    text = "\n".join(lines) + "\n"
    summary = {"slug": slug, "domain": domain, "source_language": src_lang,
               "outputs": outputs, "title": meta.get("title", book.stem)}
    return text, summary


def validate_yaml(path: Path) -> tuple[bool, str]:
    text = path.read_text(encoding="utf-8", errors="ignore")
    try:
        import yaml  # type: ignore
        data = yaml.safe_load(text) or {}
    except Exception:  # noqa: BLE001
        # fallback: key grep (system python may lack pyyaml)
        data = None
        for k in REQUIRED_KEYS:
            if not re.search(rf"^{k}:", text, re.M):
                return False, f"missing key: {k}"
        if not re.search(r"^\s+target_language:", text, re.M):
            return False, "missing requirements.target_language"
        return True, "ok (pyyaml not available; key check only)"
    if not isinstance(data, dict):
        return False, "YAML is not a mapping"
    missing = [k for k in REQUIRED_KEYS if k not in data]
    if missing:
        return False, "missing key(s): " + ", ".join(missing)
    req = data.get("requirements") or {}
    if not isinstance(req, dict) or not req.get("target_language"):
        return False, "missing requirements.target_language"
    return True, "ok"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    INPUTS.mkdir(parents=True, exist_ok=True)
    skip = {"readme.md", "readme.txt", "readme", "license", "license.md"}
    books = sorted(p for p in INPUTS.iterdir()
                   if p.is_file() and p.suffix.lower() in BOOK_EXTS
                   and not p.name.startswith(".") and p.name.lower() not in skip)
    report = {"inputs": str(INPUTS), "books": [], "created": [], "ready": [],
              "invalid": [], "all_ready": False}

    for book in books:
        yml = book.with_name(book.name + ".yaml")
        entry = {"book": book.name, "yaml": str(yml.relative_to(REPO))}
        if yml.exists():
            ok, msg = validate_yaml(yml)
            entry.update({"status": "ready" if ok else "invalid", "detail": msg})
            if ok:
                report["ready"].append(book.name)
            else:
                report["invalid"].append({"book": book.name, "detail": msg})
            report["books"].append(entry)
            continue
        ext = book.suffix.lower().lstrip(".")
        meta = {"format": ext}
        if ext == "epub":
            meta.update(epub_meta(book))
        elif ext == "pdf":
            meta.update(pdf_meta(book))
        elif ext == "md":
            meta.update(md_meta(book))
        else:
            meta.update({"title": book.stem, "sample": ""})
        text, summary = build_yaml(book, meta)
        entry.update({"status": "created", "auto_filled": summary})
        if not args.dry_run:
            yml.write_text(text, encoding="utf-8")
        entry["yaml"] = str(yml.relative_to(REPO))
        report["created"].append(book.name)
        report["books"].append(entry)

    report["all_ready"] = bool(books) and not report["created"] and not report["invalid"]
    report["no_books"] = not books

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"inputs/: {len(books)} book(s)")
        for e in report["books"]:
            print(f"- {e['book']}: {e['status']}  ({e['yaml']})")
            if e.get("detail"):
                print(f"    {e['detail']}")
        if report["no_books"]:
            print("no book files found in inputs/")
        elif report["created"]:
            print("\n已为以下书生成翻译偏好 YAML，请查看/修改后重新运行：")
            for n in report["created"]:
                print(f"  inputs/{n}.yaml")
        elif report["invalid"]:
            print("\n以下 YAML 无效，请修正：")
            for it in report["invalid"]:
                print(f"  inputs/{it['book']}.yaml — {it['detail']}")
        else:
            print("\n所有书已有翻译偏好 YAML：翻译已准备好。")
    return 1 if report["invalid"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
