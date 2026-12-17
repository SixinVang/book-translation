> 路由：本文件是 `formula-review` 的 **EPUB** 实现路径（`route=epub`）。格式路由与判定见 [`../SKILL.md`](../SKILL.md) 与 `conventions/FORMAT_ROUTING.md`。

# formula-review（公式图片 + LaTeX 代码审校）

**去重口径**：审校以唯一公式（图片文件名/sha256）为单位——双语原文/译文两侧引用同一图片时只审 **一次**，
一个 `tex` 同时服务两侧；不要为双语副本重复下结论。看到同一 image 出现两次不代表需要两份 LaTeX。

对 `formula-extract-rewrite` 产出的 `math/map.json` 做**看图审校**：每张公式位图与候选 LaTeX 代码逐条比对，
找出符号、上下标、分式/根号/求和范围、字体、括号、标点等错误，产出可回填的 `math/reviewed_map.json`。


## 硬规则（book-translation 全局）

- 只用 flash 模型（`deepseek-flash`）；禁止 pro。
- reviewer subagent **只读**：除自己的结果 JSON 外不得写任何文件；不开 rex；不跑 LaTeX。
- 主 agent 只读摘要与报告，不把全部图片/长报告读进上下文。
- `/tmp` 只用 `$BOOK_TMP`；`sleep ≤ 30s`。
- 审校任务**先切分再并行**（每批 ≤ 64，默认 12 条/批），由主 agent 统一调度；**必须在预算内尽可能多并行启动 reviewer subagents**——按可用并发槽反推批大小（批数尽量接近 `min(条目数, 每书/跨书并发上限)`），用满 64/128 槽，不要串行跑批。

## 输入 / 输出

```bash
REPO=/Users/shixinwang/workspace/book-translation
export BOOK_ROOT="$REPO/work/<slug>"
export BOOK_SLUG=<slug>
export BOOK_PY="$REPO/engine/TranslateBooksWithLLMs/.venv/bin/python"
eval "$(bash "$REPO/bin/book-tmp.sh" env "$BOOK_SLUG")"
export TMPDIR="$BOOK_TMP"
```

- 输入：`$BOOK_ROOT/math/inventory.json`、`$BOOK_ROOT/math/map.json`、`$BOOK_ROOT/math/images/`
- 输出：
  - `$BOOK_ROOT/math/review_tasks/task_NNN.md|.json`、`task_index.json`
  - `$BOOK_ROOT/math/reviews/result_NNN.json`（每个 reviewer subagent 一个）
  - `$BOOK_ROOT/math/reviewed_map.json`（合并；含每条 `review_status` 与修正后的 `tex`）
  - `$BOOK_ROOT/math/review_report.md`（统计、批次数、kind 分布 + 未决/修改清单）
- 说明：`split_review.py` 会创建 `math/reviews/` 并把旧的 `result_*.json` 归档到 `math/reviews.prev/`；`merge_review.py` 按 `review_tasks/task_index.json` 校验批次，陈旧/不属于该批次的 key 会被忽略并记入报告。

## 1. 切分审校任务

```bash
"$BOOK_PY" "$REPO/skills/formula-review/scripts/split_review.py" \
  --math-dir "$BOOK_ROOT/math" \
  --batch-size 12
```

- 从 `inventory.json` + `map.json` 生成每批 `review_tasks/task_NNN.md`（包含：id、图片路径、
  候选 `tex`、`kind`、上下文、出现位置）。
- 默认审全校验全部条目；可用 `--filter open` 或 `--filter low`（两者等价，只审 `open`/`low-confidence`）或 `--filter all`。
- 打印批次数与每批 id 清单，供主 agent 派发 subagent。

## 2. 并行 reviewer subagents（每批一个）

按 `work/settings.yaml` 并发上限分批启动 **只读 verifier subagent**（每批一个）；brief 用
`skills/formula-review/templates/REVIEWER_BRIEF.md`，必须包含：

- `BOOK_ROOT`、`BOOK_SLUG`、`BOOK_TMP`、`BOOK_PY`
- 任务文件 `$BOOK_ROOT/math/review_tasks/task_NNN.md`
- 输出文件 `$BOOK_ROOT/math/reviews/result_NNN.json`（**唯一可写文件**）
- 模型：`deepseek-flash`

reviewer 必须：
1. 用 `read` 打开每张图片与对应候选 `tex`；
2. 逐字符核对：符号/字母、上下标、分式与括号、求和/积分上下限、根号、矩阵/对齐、
   正体 `\mathrm` vs 斜体、标点与公式编号；
3. 额外核对：有编号独立公式的编号是否通过 LaTeX 公式环境生成（`\begin{equation}` + `\tag{N.M}`），
   而不是被拆成独立的 `(N.M)` 散文段落；`tex` 内不要包含编号文本本身。
4. **版式归一化（不是照抄原图排版）**：多行公式一律输出左对齐（或居中）`aligned`，每行一个对齐 `&`；
   若原图右对齐，**禁止**用行首 `&&` 模拟右对齐（会造成左空右齐、编号贴中间）。条件竖线统一 `\mid`；
   检查并修掉游离花括号、`\equiv,`、`, \cap \ldots` 等抽取残留。
5. **源书笔误**：上下文足以确定的明显笔误（如 `P(a_i \cap Y \mid S)` 应为 `a_j`）在 `corrected_tex`
   中修正，并在 `issues`/`evidence` 说明“源图作 X，按上下文修为 Y”；不能确定时判 `open`，不要猜。
5. 输出严格 JSON：

```json
{
  "<id>": {
    "verdict": "ok",
    "corrected_tex": "",
    "kind": "inline",
    "confidence": "high",
    "issues": [],
    "evidence": "图片与 tex 完全一致（…）"
  }
}
```

`verdict` 含义：
- `ok`：候选 `tex` 正确（`corrected_tex` 可留空）；
- `fix`：有误，必须给出完整 `corrected_tex`（纯数学 LaTeX，不带 `$`/`\[`）；
- `reject`：来源不是公式/图片无法识别/候选完全错误且无法给出修正；
- `open`：看不清或有歧义，需人工裁决（`issues` 必须写原因）。
`issues` 每条一句话指出差异；`evidence` 简述看图判断依据。

## 3. 合并与门禁

```bash
"$BOOK_PY" "$REPO/skills/formula-review/scripts/merge_review.py" \
  --math-dir "$BOOK_ROOT/math" \
  --results-dir "$BOOK_ROOT/math/reviews" \
  --out "$BOOK_ROOT/math/reviewed_map.json" \
  --strict
```

门禁（`--strict` 要求 0 unresolved；若未决条目已逐条记录证据并有意保留，可加 `--allow-open`）：
- `inventory.json` 所有 id 都有 review（`missing 0`）；
- `fix` 条目都有非空 `corrected_tex`；
- `reject/open` 条目逐条列入 `review_report.md` 并说明；不得静默丢弃（`--allow-open` 时未决项不阻塞 strict，但必须写证据）；
- `reviewed_map.json` 中每条含 `review_status`、最终 `tex`、`kind`、`confidence`；
- 统计：`ok/fix/reject/open` 数量、按 `kind` 的分布、批次数。
- 公式排版 lint 通过（或在报告中逐条 OPEN 说明）：

```bash
"$BOOK_PY" "$REPO/skills/formula-backfill/scripts/lint_formula_style.py" \   # 跨 skill 依赖：来自 formula-backfill
  --map "$BOOK_ROOT/math/reviewed_map.json" --strict \
  --report "$BOOK_ROOT/math/formula_lint.md"
```

门禁要求 `F1` 行首 `&&` 右对齐、`F2` `\equiv,`、`F3` `, \cap \ldots`、`F4` 花括号不平衡均为 0；
若命中，修 `reviewed_map.json` 的对应 `tex` 后重跑，不要留到回填后再手改 `.tex`。

## 4. 交接

- 把 `math/reviewed_map.json`、`math/review_report.md` 交给 `formula-backfill`；
- 若 `open/reject` 较多或 `fix` 触发规则性错误（如全批都错），回到 `formula-extract-rewrite`
  用改进后的 brief 重跑对应批次，而不是带病回填。
- 记录 `--done/--total --unit formula` 进度与 subagent 状态到 `state.json`。

## 禁止

- reviewer 不得修改 `math/map.json`、图片、`tex/` 或其它结果文件；只能写自己的 `result_NNN.json`。
- 不得用非 flash 模型；不得运行 LaTeX；不得开 rex。
- 不得跳过未审条目直接进入 `formula-backfill`。
