# latex-relayout（PDF 路径）

> 路由：本文件是 `latex-relayout` 的 **PDF** 路径，状态 `reserved-pdf`。
> 权威规则见 `conventions/FORMAT_ROUTING.md`；判定命令
> `python3 bin/bt-route.py --slug "$BOOK_SLUG" --stage relayout --json`。

## 现状与行为

- **命中本路由时不执行任何步骤（包括样式标本）、不写产物**：输出 `unsupported_format: pdf route=reserved-pdf` 即停手，由编排器记 `need-user` + `blocked`。
- 本文的 `BOOK_EPUB`、解包 `build/epub/`、`adapters/epub2tex.py` 等只吃 EPUB；公式位图也从 EPUB 解包目录抽取。

## 预留扩展点 / 说明

- `adapters/pdf2tex.py`（待建）：PDF → `tex/` 草稿（章节切分、段落/表格/图片/公式位图映射）。
- 其后的切片（`make_slices.py`）、子代理波次、公式回填、门禁与交付流程与格式无关，可直接复用适配器产出的 `tex/`。

## 完整流程（EPUB 实现路径）

- 同一 skill 的 EPUB 完整流程见 [`../epub/SKILL.md`](../epub/SKILL.md)。
- 路由入口见 [`../SKILL.md`](../SKILL.md)。
