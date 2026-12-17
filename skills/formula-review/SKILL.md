---
name: formula-review
description: >-
  Review extracted LaTeX formulas against their source bitmap images. Splits the
  formula set into batches, launches parallel read-only reviewer subagents that
  compare each image with the candidate LaTeX and issue ok/fix/reject/open
  verdicts with evidence, then merges verdicts into math/reviewed_map.json and
  math/review_report.md. Use between formula-extract-rewrite and
  formula-backfill.
---

# formula-review — 格式路由

本文件只做**路由**，不写流程细节。先判定本书格式（权威规则见 `conventions/FORMAT_ROUTING.md`）：

```bash
REPO=/Users/shixinwang/workspace/book-translation
export BOOK_SLUG=<slug>
python3 "$REPO/bin/bt-route.py" --slug "$BOOK_SLUG" --stage formula-review --json
```

| `format` | 路由 | 进入 |
|---|---|---|
| `epub` | `epub`（已实现） | [`epub/SKILL.md`](epub/SKILL.md) — 现有完整流程 |
| `pdf` | `pdf-ready`（与格式无关） | [`pdf/SKILL.md`](pdf/SKILL.md) — 按该文件差异执行 |
| 其它 | `unsupported` | 同 `pdf`：不执行任何步骤、不写产物，输出 `unsupported_format: <FORMAT> route=unsupported` 即停手 |

- 命中 `reserved-pdf` / `unsupported`：**不执行本 skill 任何步骤、不写 `work/<slug>/` 与 `outputs/<slug>/` 产物**，
  返回一行 `unsupported_format: <FORMAT> route=<route>` 与扩展位入口（见 `pdf/SKILL.md`），
  由编排器记 `need-user` + `blocked`。
- 判定失败（找不到书 / 未知格式）按 `unsupported` 处理。
