---
name: formula-visual-qa
description: >-
  Optional rendered-output visual QA for suspicious formulas and nearby LaTeX.
  Collects formula candidates from deterministic lint/defects/long or list
  formulas (or forced equation tags), renders their PDF pages to PNGs, splits
  them into many read-only visual-verifier batches, and merges verdicts into a
  report. Use only when ordinary checks are unsatisfactory or the user asks;
  do not run it proactively in routine relayout.
---

# formula-visual-qa（公式与周边 LaTeX 渲染视觉审查）

普通机械检测（`lint_formula_style.py`、`check_defects.py`、`overfull_by_section.py`、provenance、
`missing glyph` 等）已经通过，但公式附近仍有“看起来不对劲”的疑点时，用本 skill 做一轮**渲染页 + LaTeX
代码**的只读视觉复核。

## 启动策略（重要）

- **默认不主动启动**：常规翻译/重排流程不得自动调用本 skill；只在以下情况由主 agent/用户显式触发一轮：
  - 普通检测结果不理想：`lint_formula_style.py --strict` / `check_defects.py` D23–D24 有未清 finding、
    `overfull_by_section.py` 有可疑长公式、`verify_provenance` / 构建日志告警、用户反馈某处公式“看起来奇怪”；
  - 或在交付前用户明确要求对公式渲染做一轮视觉抽检。
- **检验必须并行铺满**：所有只读 visual verifier 必须按批尽可能多并行启动，用满
  `work/settings.yaml` 的 `max_subagents_per_book` 与 `global_max_subagents` 预算；不要为了省事只派 1 个
  subagent 串行跑完全部批次。批大小按候选数 / 可用并发槽调整：批数尽量接近
  `min(候选数, 可用并发槽)`，每批至少 2–4 条（候选很少时允许更小），波次不得空转。

## 硬规则（全局）

- 只用 flash 模型（`deepseek-flash`）；禁止 pro。
- visual verifier subagent **只读**：只能写自己的 `result_NNN.json`，不修改 tex/PDF/图片；**不跑 LaTeX、
  不运行 pdftoppm/pdftocairo、不开 rex**。
- 渲染由主 agent（或 coordinator）执行 `prepare_visual_qa.py`；长渲染/重建放 rex pane，单次 `sleep ≤ 30s`。
- `/tmp` 只用 `$BOOK_TMP`；脚本产物只落 `$BOOK_ROOT/audit/visual_qa/`。
- 修复仍由原流程负责人执行：公式文本问题改 `math/reviewed_map.json` + 重新回填，或改被指派的 tex；
  修完必须 `latex-builder` 重建 PDF 后再复核。

## 输入 / 输出

```bash
REPO=/Users/shixinwang/workspace/book-translation
export BOOK_ROOT="$REPO/work/<slug>"
export BOOK_SLUG=<slug>
export BOOK_PY="$REPO/engine/TranslateBooksWithLLMs/.venv/bin/python"
eval "$(bash "$REPO/bin/book-tmp.sh" env "$BOOK_SLUG")"
export TMPDIR="$BOOK_TMP"
```

- 输入：`$BOOK_ROOT/tex/`、`$BOOK_ROOT/out/book.pdf`（可选 `math/reviewed_map.json` 供定位修复）
- 输出：
  - `$BOOK_ROOT/audit/visual_qa/candidates.json|md`
  - `$BOOK_ROOT/audit/visual_qa/pages/page_NNNN.png`（候选所在页渲染图）
  - `$BOOK_ROOT/audit/visual_qa/batches/sheet_NNN.png`（每批 contact sheet，可选）
  - `$BOOK_ROOT/audit/visual_qa/tasks/task_NNN.md|json`、`tasks/index.json`
  - `$BOOK_ROOT/audit/visual_qa/results/result_NNN.json`（每个 verifier subagent 一个，**唯一可写文件**）
  - `$BOOK_ROOT/audit/visual_qa/visual_qa_report.md`、`issues.json`

## 1. 生成候选与渲染页（主 agent）

```bash
"$BOOK_PY" "$REPO/skills/formula-visual-qa/scripts/prepare_visual_qa.py" \
  --book-root "$BOOK_ROOT" \
  --batch-size 16 \
  --max-candidates 240 \
  --tags "${TAGS:-}"   # 可选：强制补入指定式号，如 13.20,13.21
```

常用参数：

- `--tags 13.20,13.21`：强制把指定编号公式加入候选（即使机械规则没命中）；
- `--all`：列入全部 display 公式（只建议小书或专项审查）；
- `--batch-size N`：默认 16；候选数已知且并发充足时按“批数≈并发槽”调小（如 240 条 / 64 并发 ≈ 4 条/批或 8 条/批分两波）；
- `--no-render`：只生成任务不渲染（PDF 尚未构建时）。
- 若本机/流程要求渲染进入 rex pane，命令放 rex pane 运行；候选生成本身很快。

脚本自动收集可疑公式：多行 `aligned`、长公式、`aligned` 行首 `&&`、`\equiv,`、`, \cap \ldots`、
未配对花括号、列表内编号/多行/长公式，以及 `--tags` 指定项；按式号 `(N.M)` 或最近小节标题定位 PDF 页码，
用 `pdftoppm` 渲染页面 PNG，并生成 2 列 contact sheet 与任务文件。

## 2. 并行只读 visual verifier subagents

读取 `tasks/index.json`，对每个 `task_NNN` 启动一个只读 verifier subagent（**尽可能多并行**，用满预算；
每波前按 `work/settings.yaml` 计算可并发槽，不要超过 `global_max_subagents`）。brief 使用
`templates/VISUAL_QA_BRIEF.md`，必须给：

- `BOOK_ROOT`、`BOOK_SLUG`、`BOOK_TMP`、`BOOK_PY`
- 任务文件 `$BOOK_ROOT/audit/visual_qa/tasks/task_NNN.md`
- 输出文件 `$BOOK_ROOT/audit/visual_qa/results/result_NNN.json`（**唯一可写**）
- 模型 `deepseek-flash`

verifier 用 `read` 看渲染页/contact sheet 和任务里的 tex 片段，逐条检查：

1. 公式整体排版是否自然：多行对齐是否左对齐/居中、是否左空右齐（行首 `&&`）、换行是否断在合理位置；
2. 是否越界/挤压正文/与编号重叠，编号 `(N.M)` 是否在公式右侧合适位置；
3. 括号、花括号、`,`/`;`/`\equiv,`/`, \cap \ldots` 等标点和符号是否像是抽取残留；
4. 行内/独立公式字体、上下标、大小是否与全书一致；
5. 公式前后 Prose 是否出现不应有的重复、粘连、断句错位或公式双份；
6. 与上下文语义是否明显矛盾（如变量写错、交叉引用不符）。

输出严格 JSON：

```json
{
  "<candidate_id>": {
    "verdict": "ok",
    "severity": "none",
    "issues": [],
    "evidence": "渲染页第 X 页与 tex 片段一致，对齐/编号/标点正常",
    "suggested_fix": ""
  }
}
```

- `verdict`: `ok | fix | open`
- `severity`: `P1` 读者可见错版/公式错误 | `P2` 排版明显不自然但可读 | `P3` 外观微瑕 | `none`
- `fix` 必须写清 `issues`、`evidence`（渲染图可见特征）与 `suggested_fix`（具体改法/改哪条 map/tex）；
- 看不清或无法判断时 `open` 并说明，不要猜。

## 3. 合并与门禁

```bash
"$BOOK_PY" "$REPO/skills/formula-visual-qa/scripts/merge_visual_qa.py" \
  --visual-dir "$BOOK_ROOT/audit/visual_qa" --strict
```

门禁（`--strict` 必须通过，或未决项逐条写理由记 OPEN）：
- `candidates.json` 所有 id 都有 result（`missing 0`）；
- 无 `fix`；无 P1/P2 `open`；
- `visual_qa_report.md` 与 `issues.json` 落盘且每条 finding 带证据/页码/建议；
- 若需修复：按 `suggested_fix` 回到 `formula-backfill`（改 `reviewed_map.json` 再回填）或 relayout 修复 →
  `latex-builder` 重建 PDF → 重跑本 skill 对修复项复核一轮，直到 strict 通过。

## 禁止

- 不得在常规流程中主动启动（不得默认自动跑；只在普通检测不理想或用户要求时触发一轮）。
- visual verifier 不得修改任何文件（除自己的 result JSON）、不得跑 LaTeX、不得开 rex。
- 不得用串行单 subagent 代替并行波次；不得跳过任务文件直接凭 tex 猜渲染结果。
