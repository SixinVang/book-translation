# formula-extract-rewrite（PDF 路径）

> 路由：本文件是 `formula-extract-rewrite` 的 **PDF** 路径，状态 `reserved-pdf`。
> 权威规则见 `conventions/FORMAT_ROUTING.md`；判定命令
> `python3 bin/bt-route.py --slug "$BOOK_SLUG" --stage formula-extract-rewrite --json`。

## 现状与行为

- **命中本路由时不执行任何步骤、不写 `math/` 产物**：输出 `unsupported_format: pdf route=reserved-pdf` 即停手。
- 本文的 `skills/formula-extract-rewrite/scripts/extract_inventory.py` 只吃 `$BOOK_EPUB` 或已解包的 `build/epub/` 目录。

## 预留扩展点 / 说明

- PDF 公式位图抽取（PDF 页/嵌图 → `math/images/`）并产出同结构 `math/inventory.json`（字段同 `../epub/SKILL.md` 的输入/输出节）。
- 其后 `formula-review` / `formula-backfill` / `formula-visual-qa` 与格式无关（`pdf-ready`），可直接复用。

## 完整流程（EPUB 实现路径）

- 同一 skill 的 EPUB 完整流程见 [`../epub/SKILL.md`](../epub/SKILL.md)。
- 路由入口见 [`../SKILL.md`](../SKILL.md)。
