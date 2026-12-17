# incremental-parallel-book-translation（PDF 路径）

> 路由：本文件是 `incremental-parallel-book-translation` 的 **PDF** 路径，状态 `reserved-pdf`。
> 权威规则见 `conventions/FORMAT_ROUTING.md`；判定命令
> `python3 bin/bt-route.py --slug "$BOOK_SLUG" --stage refine --json`。

## 现状与行为

- **Step 3.4 路由命中 `reserved-pdf` 时不进入四阶段**：按 `conventions/FORMAT_ROUTING.md` §4 记 `add-issue` → `need-user` → `set-status blocked --note "unsupported_format: pdf"`，不阻塞其它书。
- 完整 EPUB 四阶段流程（Step 0–5、Stage A/A2/B/C/D）在 `../epub/SKILL.md`。
- `pre-translation` 与引擎 `translate` 对 PDF 为 `pdf-ready`，`formula-review`/`formula-backfill`/`formula-visual-qa` 与格式无关（`pdf-ready`）；其余阶段为 `reserved-pdf`。

## 预留扩展点 / 说明

- PDF 端到端接入顺序：`book-refine`（PDF 双语契约）→ `book-review`（PDF 对齐文本）→ `formula-extract-rewrite`（PDF 位图抽取）→ `latex-relayout`（`adapters/pdf2tex.py`）。
- 各扩展点见对应 skill 的 `pdf/SKILL.md`。

## 完整流程（EPUB 实现路径）

- 同一 skill 的 EPUB 完整流程见 [`../epub/SKILL.md`](../epub/SKILL.md)。
- 路由入口见 [`../SKILL.md`](../SKILL.md)。
