# pre-translation（PDF 路径）

> 路由：本文件是 `pre-translation` 的 **PDF** 路径，状态 `pdf-ready`。
> 权威规则见 `conventions/FORMAT_ROUTING.md`；判定命令
> `python3 bin/bt-route.py --slug "$BOOK_SLUG" --stage pre-translation --json`。

## 现状与行为

- 元数据/前言/目录：`pdftotext -f 1 -l 4 "inputs/<book>.pdf" -` 读前几页（脚本已实现）。
- YAML 的 `detected.source_language` 无 `dc:language` 时按 CJK 占比判断；`format: pdf`。
- YAML 默认 `requirements.outputs: [bilingual_pdf, monolingual_pdf]`（不含 `bilingual_epub`）。
- 步骤与 `../epub/SKILL.md` 相同：只生成/校验 `inputs/<book>.pdf.yaml`，本阶段不做翻译。

## 预留扩展点 / 说明

- 本阶段已实现；PDF 进入后续阶段（refine/review/relayout）时仍为 `reserved-pdf`，由编排器标 `blocked`/`need-user`。

## 完整流程（EPUB 实现路径）

- 同一 skill 的 EPUB 完整流程见 [`../epub/SKILL.md`](../epub/SKILL.md)。
- 路由入口见 [`../SKILL.md`](../SKILL.md)。
