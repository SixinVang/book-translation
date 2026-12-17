# Audit brief（只读审计 lane 通用模板）

Working directory: `$BOOK_ROOT`（= `book-translation/work/<slug>`；先 `export BOOK_ROOT=...`、
`eval "$(bash <repo>/bin/book-tmp.sh env <slug>)"` 让 `BOOK_TMP`/`TMPDIR` 指向专属临时目录）。

Sources of truth（按实际书名/文件名替换占位符，由 orchestrator 在任务里给出具体路径）：

- `src/<bilingual epub>` — 成品双语 EPUB：每块成对出现，`div.bilingual-original`（源语言）后跟
  `div.bilingual-translation`（译文）。
- `tex/` — 生成的 LaTeX 单元（`tex/units/<stem>.tex` 或 `tex/chNN/secMM.tex`）与 `tex/book.pdf` 当前构建。
- `tex/book.toc` — 目录；页号对应 `tex/book.pdf` 的 PDF 页码。
- `out/` — 构建与检查产物（`defects.jsonl`、`provenance_report.md` 等）。

## Rules

1. **Read-only.** 不编辑任何 `.tex`/`.md`/EPUB，不跑 `xelatex`，不重建 PDF，不修改 `tex/book.pdf`。
   只允许运行 `pdftotext`、`pdftoppm`、`pdftocairo`、`pdfinfo`、python、`grep`/`rg` 和读文件；
   临时输出只能写 `$BOOK_TMP/audit/...`。
2. **先写报告再继续测量**：开始测量前先创建报告文件骨架（标题 + 各 severity 空小节）；
   任何发现立刻追加写入。被中断也不能丢掉已有结论。
3. 每条发现必须带证据：LaTeX 文件 + 行号，EPUB 文件 + 原文引文，或 PDF 页码 + 引文。
4. 报告按严重度分组：`P1`（读者可见的损坏/缺失）、`P2`（内容或版式错误）、`P3`（观感问题）。
   一行一条发现。
5. 不能核实就明说"未能核实"，不要猜。
6. **不开 rex pane、不调用 subagent、不跑长时间命令、sleep ≤ 30s**；只写自己的报告文件
   （`<BOOK_ROOT>/audit/<lane>.md`），最终回复只给 ≤15 行摘要 + 报告路径。
7. 报告正文用简体中文，标识符与路径保持 ASCII。
8. 用户反馈是最高优先级：任务里点名的问题逐条回应（已复现/已修/属源缺陷），不要漏。

## Lane 类型与关注点

| lane | 关注点 |
|---|---|
| `toc` | 目录页码、层级、缺失/重复条目；与 PDF 实际页对照 |
| `figures` | 图片是否有效、图注是否双语/丢失、图与题注是否跨页 |
| `code` | 代码块是否逐字、是否断行错位/溢出、`<pre>` 数量对账 |
| `tables` | 表格行列/表头/单元格溢出/双语格重复/缺行 |
| `headings-formulas` (mandatory) | `audit_structure_contamination.py --epub <final.epub> --strict` (H1/H2/F1/F2/W1/I1) |
| `untranslated` | 仍为源语言的段落/标题/表头/图注/版本标签（对照 EPUB 是否有译文） |
| `white-text` | PDF 中不可见文字（`skills/latex-relayout/scripts/scan_white_text.py`），白字页逐页列页码 |
| `layout` | 标题孤行、半空页、书签大纲、章节 include 数 |
