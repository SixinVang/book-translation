---
name: incremental-parallel-book-translation
description: >-
  Orchestrate the whole book-translation pipeline for all books in inputs/: run
  prepare-env, then pre-translation, then advance each ready book through refine,
  review, LaTeX relayout and delivery in parallel with per-book workspaces, dedicated
  /tmp directories and global concurrency budgets. Use subagents for planning, execution,
  verification and LaTeX building to decouple context; keep a real-time progress.md with
  every book's progress, subagents, issues, solutions, user resources needed and ETA.
  Re-entrant: resumes from work/<slug>/state.json.
---

# incremental-parallel-book-translation — 格式路由

本文件只做**路由**，不写流程细节。先判定本书格式（权威规则见 `conventions/FORMAT_ROUTING.md`）：

```bash
REPO=/Users/shixinwang/workspace/book-translation
export BOOK_SLUG=<slug>
python3 "$REPO/bin/bt-route.py" --slug "$BOOK_SLUG" --stage refine --json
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
