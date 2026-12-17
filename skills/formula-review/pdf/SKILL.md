# formula-review（PDF 路径）

> 路由：本文件是 `formula-review` 的 **PDF** 路径，状态 `pdf-ready`。
> 权威规则见 `conventions/FORMAT_ROUTING.md`；判定命令
> `python3 bin/bt-route.py --slug "$BOOK_SLUG" --stage formula-review --json`。

## 现状与行为

- 本 skill 不读取原书，只吃 `$BOOK_ROOT/math/inventory.json`、`math/map.json` 与 `math/images/`。
- 只要上游（PDF 公式提取，目前是 `formula-extract-rewrite` 的 `reserved-pdf`）产出同结构清单与位图，即可直接按 `../epub/SKILL.md` 执行全部流程。

## 预留扩展点 / 说明

- 无格式相关扩展点；PDF 落地的缺口在 `formula-extract-rewrite/pdf/SKILL.md`。

## 完整流程（EPUB 实现路径）

- 同一 skill 的 EPUB 完整流程见 [`../epub/SKILL.md`](../epub/SKILL.md)。
- 路由入口见 [`../SKILL.md`](../SKILL.md)。
