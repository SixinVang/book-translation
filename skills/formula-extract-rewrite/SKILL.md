---
name: formula-extract-rewrite
description: >-
  Extract every formula image (MathML altimg bitmaps and standalone equation
  images) from a bilingual/EPUB book, split them into batches, and run parallel
  subagent batches that read each image and rewrite it as LaTeX. Produces
  math/inventory.json, per-batch task files + contact sheets, per-batch
  part_NNN.json written by the subagents, and the merged math/map.json.
  Use before formula-review and formula-backfill in the relayout pipeline.
---

# formula-extract-rewrite（公式提取 + LaTeX 重写）

把书里的**公式位图**全部找出来、切分任务、交给若干并行 subagent 看图写成 LaTeX，最后合并成唯一映射表。
本 skill 只负责**提取 + 转写**；不负责审校（`formula-review`）和回填（`formula-backfill`）。

## 硬规则（与 book-translation 全局一致）

- **只用 flash 模型**（`deepseek-flash`）；禁止任何 pro 模型。
- 每个 subagent **不开 rex pane**；通过文件与最终输出回报。
- subagent **不跑 LaTeX**、不改 `preamble.tex` / `book.tex` / 其他 skill 产物。
- 单次 `sleep ≤ 30s`；长命令由主 agent 在 rex pane 运行（本 skill 的切分/合并脚本通常很快）。
- `/tmp` 只用每本书目录：`eval "$(bash bin/book-tmp.sh env <slug>)"` 并 `export TMPDIR="$BOOK_TMP"`。
- 数据只落盘到 `$BOOK_ROOT/math/`；不把整本图片/长日志读进主 agent 上下文。

## 输入 / 输出

环境：

```bash
REPO=/Users/shixinwang/workspace/book-translation
export BOOK_ROOT="$REPO/work/<slug>"
export BOOK_SLUG=<slug>
export BOOK_PY="$REPO/engine/TranslateBooksWithLLMs/.venv/bin/python"
export BOOK_ENV_FILE="$REPO/engine/TranslateBooksWithLLMs/.env"
eval "$(bash "$REPO/bin/book-tmp.sh" env "$BOOK_SLUG")"
export TMPDIR="$BOOK_TMP"
export BOOK_EPUB="$BOOK_ROOT/src/book.zh-bilingual.reviewed.clean.epub"   # 按实际最终双语 EPUB
```

- 输入：`$BOOK_EPUB`（或已解包的 `$BOOK_ROOT/build/epub/` 目录）。
- 输出目录：`$BOOK_ROOT/math/`
  - `inventory.json`：每个公式位图一条：`{id, image, width, height, kind_hint, occurrences:[{file,id,display,context}]}`
    - **双语去重**：同一 image/sha256 在原文侧与译文侧各出现一次只是同一公式的两个 occurrence；
      只建 **1 个任务**、写 **1 条 `tex`**，不要把双语副本当成两道公式。
  - `images/`：提取出的公式图片（给 subagent 用 `read` 直接看）
  - `tasks/task_NNN.md`、`tasks/task_NNN.json`、`tasks/index.json`
  - `sheets/sheet_NNN.png`：批量 contact sheet（可选，便于一次看图）
  - `parts/part_NNN.json`：**每个 subagent 写一个**（格式见下）
  - `map.json`：合并后的唯一映射（由 `merge_parts.py` 生成）

## 1. 切分任务（主 agent / 协调者执行）

```bash
"$BOOK_PY" "$REPO/skills/formula-extract-rewrite/scripts/extract_inventory.py" \
  --epub "$BOOK_EPUB" \
  --math-dir "$BOOK_ROOT/math" \
  --batch-size 24
```

脚本会：
1. 解析 EPUB 内所有 XHTML，识别 `<math altimg="images/…">` 与公式类 `<img>`；
2. 按图片文件名去重，记录每次出现的位置、`display` 提示和上下文文本；
3. 把图片解到 `math/images/`，生成每批 `tasks/task_NNN.md`（含 id、图片相对路径、上下文）与 contact sheet；
4. 写 `tasks/index.json`（总批次数、每批 id 列表），并在 stdout 打印摘要。

**切分要求**：每批 ≤ 64 个任务单元（默认 24 适合图片；可按 `work/settings.yaml` 覆盖）；批数再按 `max_subagents_per_book` / `global_max_subagents` 决定并发波次。

## 2. 并行 subagents 转写（每批一个）

对每一批启动一个 **worker subagent**（可多批并行；波次大小 ≤ `work/settings.yaml` 的并发上限，跨书 ≤ `global_max_subagents`）：

- brief 使用 `templates/EXTRACTOR_BRIEF.md`，必须包含：
  - `BOOK_ROOT`、`BOOK_SLUG`、`BOOK_TMP`、`BOOK_PY`
  - 本批任务文件：`$BOOK_ROOT/math/tasks/task_NNN.md`（及 json）
  - 输出文件：`$BOOK_ROOT/math/parts/part_NNN.json`（**只允许写这一个文件**）
  - 模型：`deepseek-flash`（由 orchestrator 指定；subagent 不自行改模型）
- subagent 用 `read`/看图工具逐张读取图片，输出严格 JSON：

```json
{
  "id": {"image": "MatheqEQ_0036.png", "tex": "\\lim_{n\\to\\infty} ...", "kind": "display", "confidence": "high", "notes": ""}
}
```

**公式编号**：编号属于排版信息（不写进 `tex`）；`occurrences`/`id` 保留源 `eqX.Y`/`equationNumber`，
重排阶段由 LaTeX 公式环境原生编号（`\begin{equation}\tag{N.M}\label{eq:N.M}…\end{equation}`），
不要把 `(N.M)` 当成正文散文搬运。

**排版规范（house style，适用于所有转写结果）**：
- 多行独立公式统一左对齐（或整块居中）；`aligned` 每行只用一个对齐 `&`，**禁止**用行首 `&&` 模拟原图的右对齐。
- 条件竖线统一用 `\mid`（如 `P(a_i \mid do(S_i))`）；不要把整段公式压成一行后靠自动换行。
- 只做**版式归一化**，不改数学语义。若原图/源书有明显笔误（如变量写错、游离花括号、`\equiv,`、`, \cap \ldots`），保持转写原样并在 `notes` 标出疑点、`confidence` 降为 `medium/low`，交由 `formula-review` 裁决；不要静默臆改。

`kind` 取值：
- `inline`：行内公式（用 `$…$` 回填）；`display`：独立公式（用 `\[…\]`）；
- `text`：其实是正文/标签位图（不应当作公式，如纯文字图）；
- `open`：图片不可辨认/不确定，需要人工或复核（必须写 `notes` 原因）；
- `skip`：确认不是公式且无需回填（如装饰图，必须写原因）。
`tex` 必须是**纯 LaTeX 数学内容**（不带 `$`/`\[`/`\]`）；`open`/`skip` 时可为空。

- 并发调度：主 agent 按 `work/settings.yaml` 逐波启动，**在预算内尽可能多并行**（批数/批大小按并发槽调整，用满 64/128 槽；不得串行省事），记录 `--done/--total --unit formula`（或复用 `bt.py set-stage` 的进度字段）；每波结束即可合并检查覆盖率。
- 中断续跑：只重跑缺失/失败的 `part_NNN.json`，不重跑已完成的批次。

## 3. 合并与门禁

```bash
"$BOOK_PY" "$REPO/skills/formula-extract-rewrite/scripts/merge_parts.py" \
  --math-dir "$BOOK_ROOT/math" \
  --parts-dir "$BOOK_ROOT/math/parts" \
  --out "$BOOK_ROOT/math/map.json"
```

门禁（全部通过才进入 `formula-review`）：
- `inventory.json` 中 id **全部有** `parts` 覆盖（`missing 0`）；
- 同一个 id 在多个 part 中 `tex` 冲突数 `0`（若有冲突，保留并列出交由下一阶段/人工裁决）；
- `open` / `skip` 条目逐条有 `notes`；`open` 不得静默丢弃；
- `map.json` 可被 `json.load`，`image` 字段与图片文件名一致；
- 不出现 `\inlimg`（这是回填阶段的输入，不是本阶段产物）。

## 4. 交接

- 交给 `formula-review`：`math/inventory.json`、`math/map.json`、`math/images/`、`math/parts/`。
- 交给 `formula-backfill`：经 `formula-review` 产出的 `math/reviewed_map.json`（或人工指定的 `map.json`）。
- 在 `state.json`/`issues` 记录：batch 数、公式总数、open/skip 数及原因摘要。

## 禁止

- 不把整本 PDF/EPUB 的图片一次性塞给单个 subagent。
- 不让 subagent 修改 `tex/`、`preamble.tex`、`book.tex` 或运行 `xelatex`。
- 不跳过 `open`/`skip` 条目直接进入回填。
