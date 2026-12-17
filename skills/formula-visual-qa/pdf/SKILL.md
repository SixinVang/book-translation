# formula-visual-qa（PDF 路径）

> 路由：本文件是 `formula-visual-qa` 的 **PDF** 路径，状态 `pdf-ready`。
> 权威规则见 `conventions/FORMAT_ROUTING.md`；判定命令
> `python3 bin/bt-route.py --slug "$BOOK_SLUG" --stage formula-visual-qa --json`。

## 现状与行为

- 本 skill 不读取原书，只吃构建产物 PDF 与 `$BOOK_ROOT/tex/`；候选由 `prepare_visual_qa.py` 生成到 `$BOOK_ROOT/audit/visual_qa/`。
- 只要上游产出 `tex/` 与可构建的 LaTeX 工程，即可直接按 `../epub/SKILL.md` 执行全部流程。

## 预留扩展点 / 说明

- 无格式相关扩展点。

## 完整流程（EPUB 实现路径）

- 同一 skill 的 EPUB 完整流程见 [`../epub/SKILL.md`](../epub/SKILL.md)。
- 路由入口见 [`../SKILL.md`](../SKILL.md)。
