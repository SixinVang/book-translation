# book-review（PDF 路径）

> 路由：本文件是 `book-review` 的 **PDF** 路径，状态 `reserved-pdf`。
> 权威规则见 `conventions/FORMAT_ROUTING.md`；判定命令
> `python3 bin/bt-route.py --slug "$BOOK_SLUG" --stage review --json`。

## 现状与行为

- **命中本路由时不执行任何步骤、不写产物**：输出 `unsupported_format: pdf route=reserved-pdf` 即停手，由编排器记 `need-user` + `blocked`。
- 本文的 `review_translation.py --bilingual-epub` 与各 `--epub` 审计 lane 只吃 EPUB DOM。

## 预留扩展点 / 说明

- PDF → 对齐文本 `work/<slug>/out/{en,zh}.json`（如 `make_review_dump_pdf.py`，待建），之后复用本文已有的 `--source/--translation` 对齐文本路径。
- PDF 版审计 lane（TOC/figures/code/tables）的输入适配。

## 完整流程（EPUB 实现路径）

- 同一 skill 的 EPUB 完整流程见 [`../epub/SKILL.md`](../epub/SKILL.md)。
- 路由入口见 [`../SKILL.md`](../SKILL.md)。
