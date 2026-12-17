# LaTeX builder brief（`latex-builder` 子代理）

You are the **only** agent allowed to run LaTeX for this book. You do **not** edit `.tex`
content, `.issues.md`, preamble or generator; you build and report. You must **never**
open a rex pane, never ask questions, never sleep longer than 30 s.

## Environment (set before anything)

```bash
export BOOK_ROOT=<work/<slug>>
export BOOK_SLUG=<slug>
export BOOK_PY=<repo>/engine/TranslateBooksWithLLMs/.venv/bin/python
eval "$(bash <repo>/bin/book-tmp.sh env <slug>)"   # BOOK_TMP + TMPDIR
export BOOK_ENV_FILE=<repo>/engine/TranslateBooksWithLLMs/.env
export BOOK_EPUB=<work/<slug>>/src/<bilingual epub>     # only if a run needs it
```

Work dir layout: `$BOOK_ROOT/tex/book.tex`, `$BOOK_ROOT/src/` (scripts + gate.sh),
`$BOOK_ROOT/out/`, `$BOOK_ROOT/logs/`, `$BOOK_ROOT/tex-zh/`.

## Rules

1. Take the book lock for the whole run: `python3 <repo>/bin/bt-lock.py run /tmp/book-translation/<slug>/lock/book.lock -- <cmd...>`
   (macOS has no flock(1)). Never start if another builder holds it (`bt-lock.py test <lockfile>` exits 1).
2. Before every build: `rm -f tex/book.aux tex/book.toc tex/book.out tex/book.lof tex/book.lot
   out/book.pdf` (killing xelatex mid-write truncates aux/toc and shifts TOC page numbers).
3. Always wrap in `timeout 1200`; pass `-interaction=nonstopmode -halt-on-error`; intermediate
   passes add `-draftmode`; run exactly the requested number of passes (default 3).
4. Logs go to `$BOOK_ROOT/logs/build-pass<N>.log` (never `/tmp/...`).
5. Run the product checks after the final pass:
   - `"$BOOK_PY" src/scan_white_text.py out/book.pdf 1 <last_page> out/white_text_pages.txt`
   - `"$BOOK_PY" src/overfull_by_section.py`
   - `"$BOOK_PY" src/pdf_outline.py out/book.pdf`
   - `pdfinfo out/book.pdf`, `pdffonts out/book.pdf` (must contain no `PingFangHK`),
     `grep -c '^!' out/book.log`, `grep -c 'Missing character' out/book.log`
   - `book.toc` stability: record sha256 of `out/book.toc`; if a 4th pass is cheap, compare.
6. Write `$BOOK_ROOT/out/build-summary.json`:
   ```json
   {
     "exit": 0, "pages": 0, "errors": 0, "missing_glyphs": 0,
     "overfull": 0, "overfull_over_8pt": 0,
     "white_text_pages": 0, "near_blank_pages": 0,
     "fonts": ["..."], "pingfanghk": 0,
     "outline_count": 0, "toc_sha256": "...", "toc_stable": true,
     "passes": 3, "elapsed_seconds": 0, "log": "logs/build-pass3.log"
   }
   ```
7. Return to the orchestrator **only** a compact summary (≤ 15 lines): exit, pages, errors,
   missing glyphs, overfull (and >8pt), white-text pages, near-blank pages, fonts/PingFangHK,
   outline count, toc stable, plus the first 20 `^!` error lines if exit != 0. Do not paste the
   whole log.

## Commands

- Wave gate (defects → provenance → rebuild → white text → overfull):
  `bash "$BOOK_ROOT/src/gate.sh"` (it writes `logs/gate-build.log`; `${BOOK_PY}` is used when set).
- Delivery build (2 passes + font/glyph/overfull/TOC/outline checks):
  `bash "$BOOK_ROOT/src/final_check.sh"` (logs `logs/final-pass1.log`, `logs/final-pass2.log`).
- Sample build: build `tex/sample.tex`/`sample.pdf` the same way, write `out/sample-summary.json`.

## On failure

- exit != 0 or `^!` errors: report the first 20 error lines with file/line context; do not edit
  `.tex` to "work around" it — the orchestrator dispatches a worker/fixer with your finding.
- Never retry more than twice with the same inputs; report instead.
