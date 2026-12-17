---
name: latex-relayout
description: >-
  Re-typeset a finished (often bilingual) EPUB book as a print-quality LaTeX/PDF
  with a custom house style: PingFang sans body in Chinese, smaller grey English
  source under every paragraph, LaTeX-default serif math, de-duplicated tables
  with bilingual headers, frameless callouts, ctexbook base class, blue
  emphasis. Workflow: style specimen first, formulas bitmapped-to-LaTeX, source
  slices, then one subagent per section (64 in parallel), then one read-only
  verifier per chapter third (27×3), fix waves, a per-table audit, and a
  mechanical gate (defects, provenance, invisible-text scan, overfull per
  section, outline). Ships every script and brief used on a 239-section book.
---

# latex-relayout — 格式路由

本文件只做**路由**，不写流程细节。先判定本书格式（权威规则见 `conventions/FORMAT_ROUTING.md`）：

```bash
REPO=/Users/shixinwang/workspace/book-translation
export BOOK_SLUG=<slug>
python3 "$REPO/bin/bt-route.py" --slug "$BOOK_SLUG" --stage relayout --json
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
