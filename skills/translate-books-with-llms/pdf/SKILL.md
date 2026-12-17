# translate-books-with-llms（PDF 路径）

> 路由：本文件是 `translate-books-with-llms` 的 **PDF** 路径，状态 `pdf-ready`。
> 权威规则见 `conventions/FORMAT_ROUTING.md`；判定命令
> `python3 bin/bt-route.py --slug "$BOOK_SLUG" --stage translate --json`。

## 现状与行为

- 引擎入口 `engine/TranslateBooksWithLLMs/translate.py` 直接支持 `-i book.pdf`：`src/core/pdf/` 用 PyMuPDF 抽段落/样式/表格/图片，翻译后重排 **PDF**（默认产出 `book (zh-bilingual).pdf`，**不是 EPUB**；流水线内用 `-o` 指定为 `book.zh-bilingual.pdf`）。
- CLI 用法、模型/并发/glossary/custom-instruction 等与 `../epub/SKILL.md` 相同，仅输入换成 `.pdf`。
- 差异：`--refine` 对 PDF 不适用；`--bilingual` 可用；扫描件（无文本层）抛 `PdfNoTextLayerError` 直接拒绝（不做 OCR）；加密 PDF 被拒。

## 预留扩展点 / 说明

- 引擎侧已完成。本仓库流水线的 refine/review/relayout 仍只吃 EPUB，因此这里产出的 PDF 是独立引擎交付物，**不写入** `work/<slug>/` / `outputs/<slug>/`（见 `conventions/FORMAT_ROUTING.md`）。

## 完整流程（EPUB 实现路径）

- 同一 skill 的 EPUB 完整流程见 [`../epub/SKILL.md`](../epub/SKILL.md)。
- 路由入口见 [`../SKILL.md`](../SKILL.md)。
