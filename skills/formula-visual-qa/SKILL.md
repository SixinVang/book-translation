---
name: formula-visual-qa
description: >-
  Optional rendered-output visual QA for suspicious formulas and nearby LaTeX.
  Collects formula candidates from deterministic lint/defects/long or list
  formulas (or forced equation tags), renders their PDF pages to PNGs, splits
  them into many read-only visual-verifier batches, and merges verdicts into a
  report. Use only when ordinary checks are unsatisfactory or the user asks;
  do not run it proactively in routine relayout.
---

# formula-visual-qa — 格式路由

本文件只做**路由**，不写流程细节。先判定本书格式（权威规则见 `conventions/FORMAT_ROUTING.md`）：

```bash
REPO=/Users/shixinwang/workspace/book-translation
export BOOK_SLUG=<slug>
python3 "$REPO/bin/bt-route.py" --slug "$BOOK_SLUG" --stage formula-visual-qa --json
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
