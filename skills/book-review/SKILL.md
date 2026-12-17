---
name: book-review
description: >-
  Cross-model review (审校) of a finished bilingual EPUB or aligned source/translation
  pair: run scripts/review_translation.py (deterministic issue classification, journal
  resume, issues.json/term_drift/fix_terms), locate issues in the book, apply
  term/TOC/sentence fixes with the translate.py --fix-terms chain plus audit scripts, and
  run read-only audit lanes (TOC, figures, code, tables, untranslated, white text) with
  evidence and P1/P2/P3 grading. Use as the review stage between refine and relayout.
---

# book-review — 格式路由

本文件只做**路由**，不写流程细节。先判定本书格式（权威规则见 `conventions/FORMAT_ROUTING.md`）：

```bash
REPO=/Users/shixinwang/workspace/book-translation
export BOOK_SLUG=<slug>
python3 "$REPO/bin/bt-route.py" --slug "$BOOK_SLUG" --stage review --json
```

| `format` | 路由 | 进入 |
|---|---|---|
| `epub` | `epub`（已实现） | [`epub/SKILL.md`](epub/SKILL.md) — 现有完整流程 |
| `pdf` | `reserved-pdf`（预留，未实现） | [`pdf/SKILL.md`](pdf/SKILL.md) — 停手并输出 `unsupported_format: pdf route=reserved-pdf` |
| 其它 | `unsupported` | 同 `pdf`：不执行任何步骤、不写产物，输出 `unsupported_format: <FORMAT> route=unsupported` 即停手 |

- 命中 `reserved-pdf` / `unsupported`：**不执行本 skill 任何步骤、不写 `work/<slug>/` 与 `outputs/<slug>/` 产物**，
  返回一行 `unsupported_format: <FORMAT> route=<route>` 与扩展位入口（见 `pdf/SKILL.md`），
  由编排器记 `need-user` + `blocked`。
- 判定失败（找不到书 / 未知格式）按 `unsupported` 处理。
