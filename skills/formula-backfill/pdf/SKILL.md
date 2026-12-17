# formula-backfill（PDF 路径）

> 路由：本文件是 `formula-backfill` 的 **PDF** 路径，状态 `pdf-ready`。
> 权威规则见 `conventions/FORMAT_ROUTING.md`；判定命令
> `python3 bin/bt-route.py --slug "$BOOK_SLUG" --stage formula-backfill --json`。

## 现状与行为

- 本 skill 不读取原书，只吃 `$BOOK_ROOT/tex/` 与 `math/reviewed_map.json`。
- 只要上游（PDF 版 `pdf2tex.py`，待建）产出 `tex/` 与审校映射，即可直接按 `../epub/SKILL.md` 执行全部流程。

## 预留扩展点 / 说明

- 无格式相关扩展点；PDF 落地的缺口在 `latex-relayout/pdf/SKILL.md`（`adapters/pdf2tex.py`）与 `formula-extract-rewrite/pdf/SKILL.md`。

## 完整流程（EPUB 实现路径）

- 同一 skill 的 EPUB 完整流程见 [`../epub/SKILL.md`](../epub/SKILL.md)。
- 路由入口见 [`../SKILL.md`](../SKILL.md)。
