---
name: incremental-parallel-book-translation
description: >-
  Orchestrate the whole book-translation pipeline for all books in inputs/: run
  prepare-env, then pre-translation, then advance each ready book through refine,
  review, LaTeX relayout and delivery in parallel with per-book workspaces, dedicated
  /tmp directories and global concurrency budgets. Use subagents for planning, execution,
  verification and LaTeX building to decouple context; keep a real-time progress.md with
  every book's progress, subagents, issues, solutions, user resources needed and ETA.
  Re-entrant: resumes from work/<slug>/state.json.
---

# incremental-parallel-book-translation（编排者）

主 agent 是**协调者**：不亲自读长日志/大文件，不做批量执行；用 subagent 做规划、执行、核验、构建，
用 `bin/bt.py` 维护每本书的 `state.json` 与全局 `progress.md`。

先读：`AGENTS.md`、`conventions/RUNTIME_RULES.md`、`conventions/WORKSPACE.md`、
`conventions/TMP.md`、`conventions/QUALITY_GATES.md`、`work/settings.yaml`。

## 硬规则（摘要，权威在 conventions/）

1. **只用 flash 模型**（`deepseek-flash`），禁止 `deepseek-pro` / `deepseek-v4-pro`。
2. **任何 agent 单次 `sleep ≤ 30s`**；长命令开 rex pane（`rex split -s "$REX_SESSION" -b "$REX_BLOCK"
   --split=right --ratio 30 --label "..." --focus=false --keep-open --json -- <cmd>`），用 `rex capture` 读进度。
3. **subagent 不开 rex**；`latex-builder` 是唯一可执行 xelatex/gate 的 subagent；worker/verifier/planner 禁跑 LaTeX。
4. **`/tmp` 每书专属**：`eval "$(bash bin/book-tmp.sh env <slug>)"` + `export TMPDIR="$BOOK_TMP"`；不写裸 `/tmp/<通用名>`。
5. **每书一个工作目录** `work/<slug>/`；只用 `bin/bt.py` 改状态（自动重渲染 `progress.md`）。
6. 密钥只在 `engine/TranslateBooksWithLLMs/.env`，不进对话/日志/命令行。
7. 不改原仓库 `/Users/shixinwang/workspace/TranslateBooksWithLLMs` 与既有书工程。
8. 用户明确说过：① 任何耗时操作开 rex pane（subagent 豁免）；② 不许用 glm-5.4 作为 review 替代（除非用户
   再次明确要求）；③ 目前只端到端支持 EPUB，PDF 等格式留扩展位（`skills/latex-relayout/adapters/`）。

## 参数（读 `work/settings.yaml`，单书 YAML 可覆盖）

`max_active_books=2`、`max_subagents_per_book=64`、`global_max_subagents=128`、
`translate_parallel_per_book=64`、`global_translate_parallel=96`、
`review_parallel_per_book=64`、`global_review_parallel=96`、`max_retries=2`、`build_timeout_seconds=1200`、
`max_sleep_seconds=30`、`build_passes=3`，模型见 `models:`（全 flash）。

## 每轮运行的流程

### Step 0 — 启动与互斥

```bash
REPO=/Users/shixinwang/workspace/book-translation
cd "$REPO"
mkdir -p /tmp/book-translation
# 防双开：退出码 1 说明已有 orchestrator 持锁在跑 → 报告并退出（macOS 无 flock(1)，用 bt-lock.py）
python3 bin/bt-lock.py test /tmp/book-translation/.orchestrator.lock && echo lock-free
```

### Step 1 — prepare-env（必须第一步）

按 `skills/prepare-env/SKILL.md` 执行（只读检查脚本 `check_env.py` 直接运行，无需许可）。
- 检查规则：Python 依赖用 `uv`（缺 uv 则请用户自行安装）；LaTeX 套装（MacTeX/TeX Live）只提示用户
  自行从官网安装；其余依赖用系统包管理器（macOS 用 brew；缺 brew 提醒用户手动安装）。
- required 失败 → 列出缺失与建议动作，**安装/删除/修改本机的命令（uv/brew/复制 `.env`/字体抽取等）
  逐条征得用户许可后才执行**，执行后复检；用户拒绝则记录 `needs_user` 并停在本轮（不进入翻译）。
- 其余阶段（精翻/审校/重排/交付）的正常命令直接执行，无需逐条征求许可；仅 `rm` 等危险命令需先确认。
- 通过 → 继续。

### Step 2 — pre-translation（必须第二步）

按 `skills/pre-translation/SKILL.md` 调用 `pre_translation.py --json`。
- 若本次 **created 非空**（新生成了 YAML）：向用户列出新 YAML 及自动填写项，请其查看/修改后再次运行；
  本轮到此结束（不启动翻译）。在 `progress.md` 中体现（可 `bt.py progress` 后另附一句）。
- 若 `invalid` 非空：列出并请用户修正，结束本轮。
- 若 `no_books`：报告 `inputs/` 为空。
- 若 `all_ready: true`：所有书已有 YAML → 继续。

### Step 3 — 书队列与工作区

1. 读取 `work/settings.yaml`；列出 `inputs/*.yaml` 对应书籍（跳过 `already_bilingual` 书？仍按 YAML）。
2. 对每本尚无 `work/<slug>/state.json` 的书：`"$BOOK_PY" bin/bt.py init-book "inputs/<book>"`
   （创建 `work/<slug>/`、复制 `src/book.src.<ext>`、初始化 5 个 stage、建 `/tmp/book-translation/<slug>/`）。
3. 选出本轮活跃书：状态 `running`（续跑）优先，其次 `queued`，总数 ≤ `max_active_books`；
   其余保持 `queued`（在 progress 中显示排队）。
4. 格式路由：
   - `epub` → 走下面完整四阶段（refine → review → relayout → deliver）。
   - 其它格式（pdf/docx/md…）→ 本轮**不支持端到端**：`bt.py need-user <slug> --text "格式 X 目前无端到端支持；
     扩展位：skills/latex-relayout/adapters/（md2tex.py 已留）"`，该书写 `blocked`，不阻塞其它书。

### Step 4 — 逐书推进（每书内部阶段串行；多书之间并行）

通用约定（每个阶段开始前）：
- 书级锁：`python3 bin/bt-lock.py run /tmp/book-translation/<slug>/lock/book.lock -- <cmd>`（等价 `bash bin/book-tmp.sh lock <slug> -- <cmd>`；同一时刻只允许一个阶段/波次写该书）。
- 预算：阶段开始 `N=$(bash bin/bt-budget.sh acquire <stage> <want> <cap>)`，结束 `release`。
- 子代理记录：`bt.py add-subagent <slug> --role ... --label "..." [--run-id <pi run id>]`，
  完成后 `bt.py update-subagent <slug> --run-id ... --status done|failed --note "..."`。
- 阶段状态：`bt.py set-stage <slug> <stage> running --total T --unit U`，进度用 `--done N` 更新，
  结束 `done|failed`；ETA 可用 `--eta <秒>` 覆盖（否则进展命令自动按吞吐估算）。

#### Stage A — refine（精翻）

1. 规划：派只读 **planner** subagent（1 个，`add-subagent --role planner`）读 `inputs/<book>.yaml`、
   `state.json`、源书元数据，产出下一步执行清单（glossary/style 怎么准备、预处理是否要 flatten、
   chunk/parallel 建议、风险），写 `work/<slug>/handoff/plan-refine.md`；主 agent 只读其摘要。
2. 素材：按 `skills/book-refine/SKILL.md` 第 1 步准备 `glossary/glossary.json` 与 `glossary/style.yaml`
   （`preferences.glossary: auto` 时可先 `--auto-glossary`；`style_preset` 从
   `skills/book-refine/templates/` 复制），并复制到
   `engine/TranslateBooksWithLLMs/Custom_Instructions/<slug>.yaml`（`--custom-instruction` 只收安全文件名）。
3. 执行：按 `book-refine/SKILL.md` 第 2–8 步：prep（含 `--check`）→ 可选 flatten → translate（rex pane；
   `DEEPSEEK_DISABLE_THINKING=false` 或按用户偏好；`--parallel $N`；`--bilingual`；`--glossary`；
   `--custom-instruction <slug>.yaml`；`--failure-report`）→ restore → fix_fragments → fill_gaps → verify。
   - 长任务观测：日志 `work/<slug>/logs/translate*.log`，每轮 `sleep ≤ 30s`；进度 `set-stage --done ... --total ... --unit chunk`。
   - 中断续跑：`translate.py --resume <job_id>`（不要重跑整本）。
4. 门禁：`conventions/QUALITY_GATES.md` 阶段 1 全过；失败项进 `bt.py add-issue`，能机械修就修，
   无法修/需用户决定则 `need-user` 并标 `blocked`。
5. 结束：`bt.py set-stage <slug> refine done --done N --total N --unit chunk`。

#### Stage B — review（审校）

按 `skills/book-review/SKILL.md`：
1. 主 agent 在 rex pane 跑 `review_translation.py`（`--bilingual-epub`；`REVIEW_CONCURRENCY_DEEPSEEK=$N`；
   `--out work/<slug>/out/review`）；期间每 ≤30s 查日志/调用数，更新 `--done/--total --unit passage`。
2. 派只读 **verifier/审计** subagents 跑专项 lane（`toc / figures / code / tables / untranslated / white-text`，
   用 `templates/AUDIT_BRIEF.md`）；每 lane 一个 subagent，先写报告再继续；记录 run_id。
3. 主 agent 按 issues 消费链修复（term_locator → `--fix-terms literal` → fix_toc_labels → audit_fixes →
   `--fix-terms smart` → apply_sentence_fixes），每次产出新 EPUB 文件名（不改 restored 原件）。
4. 复核：抽样重跑 review（≥10%，或 `--limit 10`），确认无新 high；`term_drift` 逐条表态。
5. 门禁：`QUALITY_GATES.md` 阶段 2；结束 `set-stage review done`。

#### Stage C — relayout（LaTeX 重排）

遵循 `skills/latex-relayout/SKILL.md`（STYLE_GUIDE.md 是契约；DEFECTS.md 是缺陷目录）。
1. **样式标本（Phase 1）**：生成 `sample/sample.pdf` 并展示页图给用户；**必须等用户明确 "ok"**——
   若未签收：`bt.py need-user <slug> --text "请审阅样式标本 work/<slug>/sample/sample.pdf 并回复 ok"`，
   阶段 `blocked`，继续其它书。
2. 准备：把 `skills/latex-relayout/scripts/*` 复制到 `work/<slug>/src/`（`gate.sh` 按 `$ROOT/src/` 找它们）；
   adapter（`adapters/epub2tex.py` 或 `adapters/docbook2tex.py`，按 EPUB 结构选择）直接从 skill 目录运行，
   不复制；字体已在仓库 `fonts/`（可软链/复制到 `$BOOK_ROOT/fonts`）；设置
   `export BOOK_ROOT=<work>/<slug> BOOK_EPUB=<bilingual epub> BOOK_SKILL_DIR=<repo>/skills/latex-relayout`，
   `BOOK_PY` 指向引擎 venv。
3. Phase 1.5 公式（若有位图公式）：`math_inventory.py inventory/sheets` → 视觉 subagent 每 sheet 一个写
   `math/part_NNN.json` → `math_merge.py` → `record_provenance.py`（改前）→ `apply` → `verify_provenance.py`。
4. Phase 2 切片与逐节：`make_slices.py`（必须断言切片数==单元数）→ 每节一个 **worker** subagent
   （`templates/WORKER_BRIEF.md`），每波 ≤64（先数单元：`239=64/64/64/47`），用 `scripts/wave.js`
   （`globalConcurrencyLimit ≤ 128`）；每波后 **latex-builder** 跑 `gate.sh`（在 rex pane 里 `tail -f` 日志
   给用户看），gate 绿才下一波；worker 记录 `--done/--total --unit section`。
5. Phase 3 核验与修复：`verify.js`（每章 3 个只读 reviewer）→ `build_fixlist.py` → `fix.js` 修复波 →
   表格逐格审计（`table_audit.js`）。
6. Phase 4 合并/终检：`latex-builder` 调 `final_check.sh`、`scan_white_text.py`、`overfull_by_section.py`、
   `pdf_outline.py`、`pdffonts`；构建门禁见 `QUALITY_GATES.md` 阶段 3；需要中文单语版时
   `make_zh_edition.py`（派生 `tex-zh/`，共享 units，不手改）。
7. 全程：worker/verifier/planner **不跑 LaTeX、不改 preamble/book.tex**；只有 `latex-builder`（每书一个，
   flock）跑 xelatex；builder 输出 `out/build-summary.json` 与 `logs/build-passN.log`，回传紧凑摘要。
8. 结束 `set-stage relayout done --done <节数> --total <节数> --unit section`。

#### Stage D — deliver（交付）

1. 建 `outputs/<slug>/`；复制成品并改名（书名取 YAML `detected.title` 或文件名）：
   - `<Title> (zh-bilingual).pdf`、`<Title> (zh).pdf`（若存在）
   - `<Title> (zh-bilingual).epub`（源为 EPUB）
   - `REPORT.md`：验收数字（页数、errors、missing glyphs、overfull、white-text pages、outline、公式
     provenance、章节/单元数）、逐项门禁结果、OPEN 清单、已知限制、产物清单。
2. 复制 glossary 快照与 `state.json` 摘要进 `outputs/<slug>/`（可选）。
3. `bt.py set-stage <slug> deliver done`；`bt.py set-status <slug> done`。
4. 可选 `--clean-tmp`：`bash bin/book-tmp.sh clean <slug>`（默认保留）。
5. 更新 `progress.md`（自动）并在回复中给用户成品路径。

### Step 5 — 进度、ETA 与收尾

- 每次变更后 `bt.py` 自动重渲染 `progress.md`；确认其中包含：所有书的阶段/进度/ETA、subagents 明细
  （running/done/failed）、遇到的问题与解决方案、需要用户提供的资源。
- ETA：阶段有 `eta_seconds` 用之；否则按 `started` 至今的 `done` 速率外推；无样本时用
  `work/settings.yaml` 的 `throughput_baselines`。
- 本轮结束时给用户：成品路径或阻塞点（需要用户提供的资源）、`progress.md` 位置、下一步何时再调用本 skill。
- 重入：任何时候再次调用本 skill，从 `work/*/state.json` 的 `running/pending` 继续；不重复已完成工作。

## 停止条件

- 需要用户动作：环境修复授权、YAML 审阅、样式标本签收、glossary/预算决策、格式不支持 → `need-user` +
  `blocked` + 回复中明确提出，然后结束本轮（不空转等待）。
- 全部书 `done` 或 `blocked`/`queued` 且当前活跃书都已完成阶段 → 正常结束本轮。

## 输出契约

- `inputs/<book>.yaml`（翻译要求+偏好）；`work/<slug>/state.json`；根 `progress.md`；
  `outputs/<slug>/`（成品 + REPORT.md）；`/tmp/book-translation/<slug>/`（可再生临时）。
- 不修改源仓库与既有书工程；不在 `/tmp` 根留裸文件；不泄露密钥。
