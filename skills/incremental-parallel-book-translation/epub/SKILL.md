> 路由：本文件是 `incremental-parallel-book-translation` 的 **EPUB** 实现路径（`route=epub`）。格式路由与判定见 [`../SKILL.md`](../SKILL.md) 与 `conventions/FORMAT_ROUTING.md`。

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
export BOOK_PY="$REPO/engine/TranslateBooksWithLLMs/.venv/bin/python"
export BOOK_ENV_FILE="$REPO/engine/TranslateBooksWithLLMs/.env"
mkdir -p /tmp/book-translation
# 防双开：退出码 1 说明已有 orchestrator 持锁在跑 → 报告并退出（macOS 无 flock(1)，用 bt-lock.py）
python3 bin/bt-lock.py test /tmp/book-translation/.orchestrator.lock && echo lock-free
```

### Step 1 — prepare-env（必须第一步）

按 `skills/prepare-env/SKILL.md` 执行（只读检查脚本 `check_env.py` 直接运行，无需许可）。
- 检查规则：Python 依赖用 `uv`（缺 uv 则请用户自行安装）；LaTeX 套装（MacTeX/TeX Live）只提示用户
  自行从官网安装；其余依赖用系统包管理器（macOS 用 brew；缺 brew 提醒用户手动安装）。
- required 失败 → 列出缺失与建议动作，**安装/删除/修改本机的命令（uv/brew/复制 `.env`/字体抽取等）
  逐条征得用户许可后才执行**，执行后复检；用户拒绝则停在本轮（不进入翻译）。若已有书的
  `work/<slug>/state.json` 用 `bt.py need-user` 记录；尚无任何 state 时直接在回复与 `progress.md` 中报告。
- 其余阶段（精翻/审校/重排/交付）的正常命令直接执行，无需逐条征求许可；仅 `rm` 等危险命令需先确认。
- 通过 → 继续。

### Step 2 — pre-translation（必须第二步）

按 `skills/pre-translation/epub/SKILL.md` 调用 `pre_translation.py --json`。
- 若本次 **created 非空**（新生成了 YAML）：向用户列出新 YAML 及自动填写项，请其查看/修改后再次运行；
  本轮到此结束（不启动翻译）。在 `progress.md` 中体现（可 `bt.py progress` 后另附一句）。
- 若 `invalid` 非空：列出并请用户修正，结束本轮。
- 若 `no_books`：报告 `inputs/` 为空。
- 若 `all_ready: true`：所有书已有 YAML → 继续。

### Step 3 — 书队列与工作区

1. 读取 `work/settings.yaml`；列出 `inputs/*.yaml` 对应书籍（`already_bilingual: true` 的书仍按 YAML 处理，不跳过）。
2. 对每本尚无 `work/<slug>/state.json` 的书：`"$BOOK_PY" bin/bt.py init-book "inputs/<book>"`
   （创建 `work/<slug>/`、复制 `src/book.src.<ext>`、初始化 5 个 stage、建 `/tmp/book-translation/<slug>/`）。
3. 选出本轮活跃书：状态 `running`（续跑）优先，其次 `queued`，总数 ≤ `max_active_books`；
   其余保持 `queued`（在 progress 中显示排队）。
4. 格式路由（权威规则见 `conventions/FORMAT_ROUTING.md`；判定用脚本，不自写逻辑）：
   ```bash
   python3 bin/bt-route.py --slug "<slug>" --stage refine --json
   ```
   - `format=epub`（`route=epub`, `supported=true`）→ 走下面完整四阶段
     （refine → review → relayout → deliver）。
   - `format=pdf`（`route=reserved-pdf`, `supported=false`, `entry=<entry>`）→ 本轮**不支持端到端**：
     `bt.py add-issue <slug> --text "格式 pdf 路由 reserved-pdf 未实现；扩展位见 <entry>"` →
     `bt.py need-user <slug> --text "格式 pdf 目前无端到端支持（扩展位：<entry>，全阶段见 conventions/FORMAT_ROUTING.md §3）"` →
     `bt.py set-status <slug> blocked --note "unsupported_format: pdf"`；不阻塞其它书。
     `<entry>` 取 `bt-route.py --json` 输出的 `entry` 字段（如 `skills/book-refine/pdf/SKILL.md`。
   - 其它格式（`route=unsupported`）→ 同 `pdf` 处理（`unsupported_format: <fmt>`；`entry` 为空，
     扩展位见 `conventions/FORMAT_ROUTING.md`）。
   - 各 skill 入口（根 `SKILL.md`）只负责按 `bin/bt-route.py --stage <stage>` 选择 `epub/` 或 `pdf/` 流程，
     不重复判定逻辑；`pre-translation` 与引擎 `translate` 对 PDF 为 `pdf-ready`，公式
     review/backfill/visual-qa 与格式无关（`pdf-ready`）。

### Step 4 — 逐书推进（每书内部阶段串行；多书之间并行）

通用约定（每个阶段开始前）：
- 书级锁：`python3 bin/bt-lock.py run /tmp/book-translation/<slug>/lock/book.lock -- <cmd>`（等价 `bash bin/book-tmp.sh lock <slug> -- <cmd>`；同一时刻只允许一个阶段/波次写该书）。
- 预算：阶段开始 `N=$(bash bin/bt-budget.sh acquire <stage> <want> <cap>)`，结束 `bash bin/bt-budget.sh release <stage> "$N"`。
- 子代理记录：`bt.py add-subagent <slug> --role ... --label "..." [--run-id <pi run id>]`，
  完成后 `bt.py update-subagent <slug> --run-id ... --status done|failed --note "..."`。
- 阶段状态：`bt.py set-stage <slug> <stage> running --total T --unit U`，进度用 `--done N` 更新，
  结束 `done|failed`；ETA 可用 `--eta <秒>` 覆盖（否则进展命令自动按吞吐估算）。

#### Stage A — refine（精翻）

1. 规划：派只读 **planner** subagent（1 个，`add-subagent --role planner`）读 `inputs/<book>.yaml`、
   `state.json`、源书元数据，产出下一步执行清单（glossary/style 怎么准备、预处理是否要 flatten、
   chunk/parallel 建议、风险），写 `work/<slug>/handoff/plan-refine.md`；主 agent 只读其摘要。
2. 素材：按 `skills/book-refine/epub/SKILL.md` 第 1 步准备 `glossary/glossary.json` 与 `glossary/style.yaml`
   （`preferences.glossary: auto` 时可先 `--auto-glossary`；`style_preset` 从
   `skills/book-refine/templates/` 复制），并复制到
   `engine/TranslateBooksWithLLMs/Custom_Instructions/<slug>.yaml`（`--custom-instruction` 只收安全文件名）。
3. 执行：按 `skills/book-refine/epub/SKILL.md` 第 2–8 步：prep（含 `--check`）→ 可选 flatten → translate（rex pane；
   `DEEPSEEK_DISABLE_THINKING=false` 或按用户偏好；`--parallel $N`；`--bilingual`；`--glossary`；
   `--custom-instruction <slug>.yaml`；`--failure-report`）→ restore → fix_fragments → fill_gaps → verify。
   - 长任务观测：日志 `work/<slug>/logs/translate*.log`，每轮 `sleep ≤ 30s`；进度 `set-stage --done ... --total ... --unit chunk`。
   - 中断续跑：`translate.py --resume <job_id>`（不要重跑整本）。
   - **并行预取公式**：`prep` 完成后立即按下方 Stage A2 启动公式提取/转写/审校 subagents，与 translate 同时进行。
4. 门禁：`conventions/QUALITY_GATES.md` 阶段 1 全过；失败项进 `bt.py add-issue`，能机械修就修，
   无法修/需用户决定则 `need-user` 并标 `blocked`。
5. 结束：`bt.py set-stage <slug> refine done --done N --total N --unit chunk`。

#### Stage A2 — 公式预取（refine 期间并行，提前准备 LaTeX 公式）

翻译进行期间即可从源 EPUB（`$BOOK_ROOT/src/book.protected.epub`）启动公式预处理；公式位图与语言无关，
翻译不会改变图片内容/文件名，提前产出 `math/reviewed_map.json` 供 relayout 直接使用。
**双语去重**：同一 image/sha256 在原文/译文两侧各出现一次只算一个公式（1 个任务、1 份 `tex`、1 次审校）。
重排渲染时仅**独立公式块**（display/`informalEquation`）在同一双语对只输出一次 LaTeX；**含行内公式的
散文段落仍要正常双语**（保留中文译文 + 英文原文），不能因去重丢掉证明/正文的中文翻译。

0. **触发条件**：源书含公式位图（`<math altimg=...>` 或公式 `<img>`）时执行；无位图则记录
   `math/no_bitmaps.flag` 并在 relayout 记录“零位图路径”，不阻塞翻译。
1. **提取/切分**（主 agent，可在 translate 运行期间并行）：
   ```bash
   "$BOOK_PY" "$REPO/skills/formula-extract-rewrite/scripts/extract_inventory.py" \
     --epub "$BOOK_ROOT/src/book.protected.epub" --math-dir "$BOOK_ROOT/math" --batch-size 24
   ```
   产出 `math/inventory.json`、`math/images/`、`math/tasks/task_NNN.md|json`、contact sheets。
2. **并行转写**：按批启动 worker subagents（每批一个，`skills/formula-extract-rewrite/templates/EXTRACTOR_BRIEF.md`，模型
   `deepseek-flash`，在 `max_subagents_per_book` / `global_max_subagents` 预算内尽量铺满并行波次；subagent 只写自己的
   `math/parts/part_NNN.json`）。所有公式 id 覆盖后跑
   `merge_parts.py --math-dir $BOOK_ROOT/math --strict` → `math/map.json`。
3. **并行审校**：`split_review.py --math-dir $BOOK_ROOT/math --batch-size 30` 切分，按批启动审校
   subagent（`skills/formula-review/templates/REVIEWER_BRIEF.md`，只写 `math/reviews/result_NNN.json`）；**按可用并发槽调整批大小，
   尽量用满并发而不是串行**，完成后
   `merge_review.py --math-dir $BOOK_ROOT/math --strict` → `math/reviewed_map.json` +
   `math/review_report.md`。门禁：`missing 0`、`fix` 有 `corrected_tex`、`open/reject` 逐条记录。
4. **与 translate 并行**：公式 subagent 占用独立的 subagent 并发槽，不要挤占 translate 的
   `--parallel` 连接/预算；两者可同时推进但都写 `bt.py set-stage` 进度（公式用 `--unit formula`），
   每波 `sleep ≤ 30s` 轮询日志/结果文件；translate 中断续跑不受影响。
5. **结果落盘备用**：保留 `math/inventory.json`、`math/map.json`、`math/reviewed_map.json`、
   `math/review_report.md` 与 occurrence 台账（`positions`/式号在 inventory occurrences 中）。
   若提前处理失败/被中断：不阻塞 refine 门禁，记 `bt.py add-issue`，relayout 阶段回退到
   `skills/latex-relayout/epub/SKILL.md` Phase 1.5 的原流程重做。
6. **重入**：`math/reviewed_map.json` 已存在且 `review_report.md` 显示 `missing 0` 时直接复用，
   不重复跑公式 subagent；源书或图片哈希变化时才重建。

#### Stage B — review（审校）

按 `skills/book-review/epub/SKILL.md`：
1. 主 agent 在 rex pane 跑 `review_translation.py`（`--bilingual-epub`；`REVIEW_CONCURRENCY_DEEPSEEK=$N`；
   `--out work/<slug>/out/review`）；期间每 ≤30s 查日志/调用数，更新 `--done/--total --unit passage`。
2. 派只读 **verifier/审计** subagents 跑专项 lane（`toc / figures / code / tables / untranslated / white-text / headings-formulas`，
   用 `skills/book-review/templates/AUDIT_BRIEF.md`）；按范围/维度切分并在预算内**尽可能多并行**（lane 大时拆子范围，用满并发槽），
   先写报告再继续；记录 run_id。
   其中 **headings-formulas** 必跑：运行
   `skills/book-review/scripts/audit_structure_contamination.py --epub <final.epub> --strict`，检查
   标题被上一段尾句污染、MathML 中文泄漏、informalEquation 扁平公式文本、整章双语包裹（c004/c007/c010
   类）；P1/P2 未处置不得进入 relayout。
3. 主 agent 按 issues 消费链修复（term_locator → `--fix-terms literal` → fix_toc_labels → audit_fixes →
   `--fix-terms smart` → apply_sentence_fixes），每次产出新 EPUB 文件名（不改 restored 原件）。
4. 复核：抽样重跑 review（≥10%，或 `--limit 10`），确认无新 high；`term_drift` 逐条表态。
4.5 **结构污染两阶段修复 + 并行验证**：若 `headings-formulas` lane/结构审计发现标题尾句串位、
   MathML 中文、扁平公式文本或整章包裹，按 `book-review` §2.5 运行
   `repair_structure_contamination.py scan`（一次列全案例+位置，先向用户汇报）→ `fix`（写
   `src/book.zh-bilingual.repaired.epub`，不覆盖前版）→ 再 `scan` 必须 0 → 按章切分只读验证
   subagents（15 章+front/back 通常 16 个）验证标题/前缀落点/译文 CJK 不丢/公式守恒/锚点，写
   `audit/verify_*.md`；**P1 全清**后 relayout 使用 repaired EPUB。
5. 门禁：`QUALITY_GATES.md` 阶段 2；结束 `set-stage review done`。

#### Stage C — relayout（LaTeX 重排）

遵循 `skills/latex-relayout/epub/SKILL.md`（STYLE_GUIDE.md 是契约；DEFECTS.md 是缺陷目录）。
1. **样式标本（Phase 1）**：生成 `sample/sample.pdf` 并展示页图给用户；**必须等用户明确 "ok"**——
   若未签收：`bt.py need-user <slug> --text "请审阅样式标本 work/<slug>/sample/sample.pdf 并回复 ok"`，
   阶段 `blocked`，继续其它书。
2. 准备：把 `skills/latex-relayout/scripts/*` 复制到 `work/<slug>/src/`（`gate.sh` 按 `$ROOT/src/` 找它们）；
   adapter（`skills/latex-relayout/adapters/epub2tex.py` 或 `skills/latex-relayout/adapters/docbook2tex.py`，按 EPUB 结构选择）直接从 skill 目录运行，
   不复制；字体已在仓库 `fonts/`（可软链/复制到 `$BOOK_ROOT/fonts`）；设置
   `export BOOK_ROOT=<work>/<slug> BOOK_EPUB=<bilingual epub> BOOK_SKILL_DIR=<repo>/skills/latex-relayout`，
   `BOOK_PY` 指向引擎 venv。
3. Phase 1.5 公式（若有位图公式）：**优先复用 Stage A2 预取的 `math/reviewed_map.json`**（校验
   `review_report.md` 为 `missing 0` 且图片哈希与当前 EPUB 匹配）：
   `record_provenance.py`（改前）→ 用 `skills/formula-backfill/scripts/backfill_latex.py` 把 tex 中
   `\inlimg{高度}{图片}` 按 `kind` 回填为 `$…$` / `\[…\]`（先 `--dry-run` 再实写）；
   **双语公式只排一次**（同一双语对两侧重复的公式去重，优先原文侧/display，丢弃译文侧重复与扁平
   MathML 文本）；
   **证明结束方块**：`■`/`∎` 用 `\proofend`（`\hfill$\blacksquare$`）单独一行**居右**，方块后不得有任何标点，
   且双语版只保留一份；
   **公式编号必须使用 LaTeX 原生编号**：有编号独立公式用
   `\begin{equation}\tag{N.M}\label{eq:N.M} … \end{equation}`，无编号用 `\[…\]`，禁止把
   `(3.1)` 作为单独的 zhblock/enblock 散文段落输出 →
   `verify_provenance.py`。
   若预取结果不存在/不完整：回退原流程——`math_inventory.py inventory/sheets` → 视觉 subagent 每 sheet 一个
   写 `math/part_NNN.json` → `math_merge.py` → `record_provenance.py` → `apply` → `verify_provenance.py`，
   并把缺失原因记 `bt.py add-issue`。
4. Phase 2 切片与逐节：`make_slices.py`（必须断言切片数==单元数）→ 每节一个 **worker** subagent
   （`skills/latex-relayout/templates/WORKER_BRIEF.md`），每波 ≤64（先数单元：`239=64/64/64/47`），用 `skills/latex-relayout/scripts/wave.js`
   （`globalConcurrencyLimit ≤ 128`）；每波后 **latex-builder** 跑 `gate.sh`（在 rex pane 里 `tail -f` 日志
   给用户看），gate 绿才下一波；worker 记录 `--done/--total --unit section`。
5. Phase 3 核验与修复：`verify.js`（每章 3 个只读 reviewer；按并发槽切分并尽量铺满并行，如 27×3 可放宽为更小单元，
   只要预算允许）→ `build_fixlist.py` → `fix.js` 修复波 → 表格逐格审计（`table_audit.js`）。
6. Phase 4 合并/终检：`latex-builder` 调 `final_check.sh`、`scan_white_text.py`、`overfull_by_section.py`、
   `pdf_outline.py`、`pdffonts`；构建门禁见 `QUALITY_GATES.md` 阶段 3；需要中文单语版时
   `make_zh_edition.py`（派生 `tex-zh/`，共享 units，不手改）。
6.5 **可选公式渲染视觉审查（不主动启动）**：仅当普通检测结果不理想（`lint_formula_style.py` / D23–D24 /
   `overfull_by_section.py` / 构建日志告警未清，或用户反馈某处公式看起来奇怪）时，才按
   `skills/formula-visual-qa/epub/SKILL.md` 执行一轮：`prepare_visual_qa.py` 渲染候选页 → 在并发预算内
   **尽可能多并行**启动只读 visual verifier subagents → `merge_visual_qa.py --strict`；常规流程默认不启动。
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
