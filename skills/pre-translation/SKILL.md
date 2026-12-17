---
name: pre-translation
description: >-
  Scan inputs/ and make sure every book has a translation-preference YAML. For each book
  without a YAML, read its title, metadata, preface and TOC, auto-fill translation
  requirements and preferences (target language, outputs, domain, style preset, glossary
  mode, chunk/parallel settings, flash-only models) and guide the user to review the file.
  Re-entrant and idempotent: once every book has a YAML it writes nothing and only reports
  that translation is ready. Use before starting any translation run.
---

# pre-translation

让 `inputs/` 下的每一本书都有翻译偏好 YAML；可重入——**所有书都有 YAML 之后什么都不做，只报告已准备好**。

## 输入 / 输出

- 扫描 `inputs/` 下所有书文件（`.epub .pdf .docx .md .txt .srt .fb2 .mobi .azw3`；忽略 `*.yaml` 与隐藏文件）。
- 每本书对应 `inputs/<bookfile>.yaml`（同目录、同文件名 + `.yaml`），包含：
  - `requirements:` 流水线契约：`target_language`、`outputs`、`stages`、`models`（只允许 flash）。
  - `preferences:` 自动推断、用户可改：`domain`、`register`、`style_preset`、`glossary`、
    `max_tokens_per_chunk`、`parallel`、`toc_depth`、`relayout_style`。
  - `detected:` 从元数据/前言/TOC 推断的标题、作者、源语言、章节数、词数、是否已双语。
  - `review_status:` `auto_filled: true` / `user_reviewed: false` / `filled_at`。
  - `notes:` 自动填写依据（领域命中分数等）。

## 步骤

1. 运行：

   ```bash
   python3 skills/pre-translation/scripts/pre_translation.py --json
   # 或人读： python3 skills/pre-translation/scripts/pre_translation.py
   ```

2. **只读/幂等**：脚本只为缺 YAML 的书新建 YAML；**已存在的 YAML 绝不修改**（只做结构校验）。
3. 根据 `report.created` / `report.ready` / `report.invalid` 向用户报告：
   - 有新建（`created`）：列出每本新 YAML 的路径与自动填写的关键项（目标语言、outputs、domain、
     style_preset、glossary、模型），**请用户打开查看并修改**；说明"确认/修改后再次运行即可开始翻译"。
     向用户明确提出审阅请求（这是"引导用户查看更新"的一步）。本轮到此为止，不启动翻译。
   - 有无效（`invalid`）：列出 YAML 路径与缺失字段（如缺 `requirements.target_language`），请用户修正后重跑。
   - 无新建、无无效、有书（`all_ready: true`）：报告"所有书已有翻译偏好 YAML，翻译已准备好"，
     不做任何写入，把 ready 状态交回 orchestrator。
   - 无书（`no_books: true`）：报告 `inputs/` 为空，提示用户把书放进去。
4. 可选的下一步（仅在用户同意后）：用 `bin/bt.py init-book inputs/<book>` 为书建 `work/<slug>/`。

## 自动填写规则（脚本实现）

- **元数据**：EPUB 读 `*.opf` 的 `dc:title / dc:creator / dc:language`、spine 数量、XHTML 标题；
  PDF 用 `pdftotext -f 1 -l 4` 读前几页；MD 读第一个 `#` 标题与开头文本。
- **领域**：关键词打分（quantitative-finance / machine-learning / systems-operations /
  mathematics / programming → 否则 general-technical），填 `preferences.domain` 与 `style_preset`。
- **源语言**：优先 EPUB `dc:language`，否则按 CJK 占比判断。
- **输出形态**：EPUB 默认 `[bilingual_pdf, monolingual_pdf, bilingual_epub]`；其他格式默认
  `[bilingual_pdf, monolingual_pdf]`。
- **模型**：`translate: deepseek-flash`、`review: deepseek-flash`、`review_reasoning_effort: high`
  （**禁止 deepseek-pro / deepseek-v4-pro**）。
- **默认偏好**：`max_tokens_per_chunk: 800`（2000 时占位符失败率 18.4%，800 时 6.1%）、`parallel: 64`、
  `toc_depth: 2`、`relayout_style: house-v1`。
- 用户修改 YAML 后无需重跑脚本；orchestrator 读 YAML 作为契约。

## 禁止

- 覆盖/重写已存在的 YAML；为不存在的书创建 YAML；修改书文件本身。
- 在没有 YAML 的情况下自行调用翻译（必须让用户先过目 pre-translation 生成的偏好）。
