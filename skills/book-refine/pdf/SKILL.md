# book-refine（PDF 路径）

> 路由：本文件是 `book-refine` 的 **PDF** 路径，状态 `reserved-pdf`。
> 权威规则见 `conventions/FORMAT_ROUTING.md`；判定命令
> `python3 bin/bt-route.py --slug "$BOOK_SLUG" --stage refine --json`。

## 现状与行为

- **命中本路由时不执行任何步骤、不写 `work/<slug>/` 或 `outputs/<slug>/` 产物**：输出一行 `unsupported_format: pdf route=reserved-pdf` 即停手，由编排器记 `need-user` + `blocked`。
- 本文的文件名约定（`book.src.epub` → `protected/flat/zh-bilingual/restored/filled.epub`）、`prep.py`/`restore.py`/`codemap.json` 与 `bilingual-original`/`bilingual-translation` 双语数据契约只对 EPUB 成立。

## 预留扩展点 / 说明

- PDF 版代码保护/还原（`prep`/`restore` 等价物）与 `codemap.json`。
- PDF 版双语数据契约（当前契约是 EPUB DOM 类）。
- 引擎 `translate.py -i book.pdf` 已能直翻产出 PDF（`--refine` 不适用），但 protected/restore/fix_fragments/fill_gaps/verify 链路尚未接 PDF。

## 完整流程（EPUB 实现路径）

- 同一 skill 的 EPUB 完整流程见 [`../epub/SKILL.md`](../epub/SKILL.md)。
- 路由入口见 [`../SKILL.md`](../SKILL.md)。
