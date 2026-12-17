---
name: translate-books-with-llms
description: >-
  Translate a full-length book, document, or subtitle file (EPUB, DOCX, PDF, SRT, or
  TXT) into another language by running the official TranslateBooksWithLLMs CLI
  (translate.py). Preserves chapter structure, inline formatting, and SRT
  timecodes; supports local (Ollama) or cloud LLM providers, per-book
  glossaries, an optional literary refinement pass, and resume-on-interrupt.
  Use when a user supplies a real book / subtitle / document file plus a target
  language and wants the whole file translated end-to-end, rather than pasting a
  single passage into a chat window.
---

# translate-books-with-llms — 格式路由

本文件只做**路由**，不写流程细节。先判定本书格式（权威规则见 `conventions/FORMAT_ROUTING.md`）：

```bash
REPO=/Users/shixinwang/workspace/book-translation
export BOOK_SLUG=<slug>
python3 "$REPO/bin/bt-route.py" --slug "$BOOK_SLUG" --stage translate --json
```

| `format` | 路由 | 进入 |
|---|---|---|
| `epub` | `epub`（已实现） | [`epub/SKILL.md`](epub/SKILL.md) — 现有完整流程 |
| `pdf` | `pdf-ready`（引擎已支持） | [`pdf/SKILL.md`](pdf/SKILL.md) — 按该文件差异执行 |
| 其它 | `unsupported` | 同 `pdf`：不执行任何步骤、不写产物，输出 `unsupported_format: <FORMAT> route=unsupported` 即停手 |

- 命中 `reserved-pdf` / `unsupported`：**不执行本 skill 任何步骤、不写 `work/<slug>/` 与 `outputs/<slug>/` 产物**，
  返回一行 `unsupported_format: <FORMAT> route=<route>` 与扩展位入口（见 `pdf/SKILL.md`），
  由编排器记 `need-user` + `blocked`。
- 判定失败（找不到书 / 未知格式）按 `unsupported` 处理。
