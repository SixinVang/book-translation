# Local changes vs upstream TranslateBooksWithLLMs

- Upstream: https://github.com/hydropix/TranslateBooksWithLLMs (AGPL-3.0, author @hydropix)
- Base commit: see `UPSTREAM_BASE.txt`
- Full tracked diff: `local-changes.diff`
- Snapshot excludes: `.venv/`, `.git/`, `data/` (jobs/glossaries DBs, uploads), `tests/`, `benchmark/`,
  `.env` (secrets), and the book files that lived in the original repo root.

## Tracked modifications (16 files, +418/−35)

| file | local change |
|---|---|
| `translate.py` | add `--bilingual` CLI flag |
| `src/config.py` | `MAX_HTTP_CONNECTIONS`, `MAX_KEEPALIVE_CONNECTIONS`, `MAX_CONCURRENT_FILES` env settings |
| `src/core/epub/body_reassembly.py` | bilingual pairing / body reassembly fixes |
| `src/core/epub/boilerplate_filter.py` | boilerplate detection fix |
| `src/core/epub/book_loop.py` | book-wide window concurrency (translation and accounting separated to keep resume semantics) |
| `src/core/epub/book_state.py`, `chunk_loop.py`, `chunk_settings.py`, `document_translation.py`, `run_context.py`, `translator.py` | supporting changes for the above |
| `src/core/job/config.py` | job config plumbing for the new options |
| `src/core/llm/base.py` | `reasoning_effort` / provider option handling |
| `tests/unit/...` | three unit-test additions (tests are not included in this snapshot) |

## Untracked additions copied from the original working tree

- `scripts/review_translation.py`, `scripts/term_locator.py`, `scripts/audit_fixes.py`,
  `scripts/apply_sentence_fixes.py`, `scripts/fix_toc_labels.py` (cross-model review + fix chain;
  also mirrored in `skills/book-review/scripts/` with env/path adaptations)
- `Custom_Instructions/zh_technical_natural_order.yaml` (Chinese natural-order style preset)

## Not modified here

- No translation business-logic changes were made in this snapshot beyond the original working tree's diff.
- The LaTeX generators live in `skills/latex-relayout/adapters/` and were only path-adapted
  (`BOOK_ROOT`, `BOOK_EPUB` env vars), not changed in behaviour.

## Key configuration notes (see skills/translate-books-with-llms/SKILL.md)

- `MAX_TOKENS_PER_CHUNK=800` is the validated setting (2000 → 18.4% placeholder failures; 800 → 6.1%, 0 failed chunks).
- `MAX_PARALLEL_TRANSLATIONS=64` + `MAX_HTTP_CONNECTIONS=64` (the httpx pool is the real in-flight ceiling).
- `--custom-instruction` only accepts a safe filename inside `Custom_Instructions/`; an absolute path is
  silently ignored (verified in the Lustre run log).
- Glossary is snapshotted at job start; edits during a run/resume do not apply.
- Flash models only in this repository: `deepseek-flash` / `deepseek-v4-flash`; do not use deepseek-pro.
