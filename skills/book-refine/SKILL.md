---
name: book-refine
description: >-
  Refined translation (精翻) of a structured book EPUB: protect verbatim code with
  sentinels and restore it after translation, optionally flatten cross-page wrapper
  containers, run TranslateBooksWithLLMs translate.py (bilingual, glossary, custom
  instruction, failure report, resumable), then repair fragments, fill untranslated
  blocks and verify structural integrity. Use for the refine stage of an EPUB book after
  its preference YAML exists and before review/relayout.
---

# book-refine（精翻）

把一本英文（或其它源语言）书变成**结构保真的双语 EPUB**：代码逐字保留、术语/风格受控、
漏译回填、结构有门禁。引擎入口是 `engine/TranslateBooksWithLLMs/translate.py`（用法见
`translate-books-with-llms` skill）。

## 前置环境（每个命令都要带）

```bash
REPO=/Users/shixinwang/workspace/book-translation   # 以实际仓库为准
export BOOK_ROOT="$REPO/work/<slug>"
export BOOK_PY="$REPO/engine/TranslateBooksWithLLMs/.venv/bin/python"
export BOOK_ENV_FILE="$REPO/engine/TranslateBooksWithLLMs/.env"
eval "$(bash "$REPO/bin/book-tmp.sh" env <slug>)"    # 导出 BOOK_SLUG / BOOK_TMP / TMPDIR
export BOOK_SRC_EPUB="$BOOK_ROOT/src/book.src.epub"
export BOOK_CODEMAP="$BOOK_ROOT/src/codemap.json"
export BOOK_PROTECTED_EPUB="$BOOK_ROOT/src/book.protected.epub"
export BOOK_FLAT_EPUB="$BOOK_ROOT/src/book.flat.epub"
export BOOK_ZH_EPUB="$BOOK_ROOT/src/book.zh-bilingual.restored.epub"
```

- 并发：翻译前用 `bash "$REPO/bin/bt-budget.sh" acquire translate 64 96` 拿额度 `N`，命令用
  `--parallel "$N"`，结束后 `release translate "$N"`。
- 长命令（translate / fill_gaps）开 rex pane，`sleep ≤ 30s` 轮询日志/状态文件。
- 模型：`-m deepseek-flash`（或 `deepseek-v4-flash`），**禁止 deepseek-pro**。
- 引擎 `.env` 关键项（在 `engine/TranslateBooksWithLLMs/.env`，不要写进对话）：
  `MAX_TOKENS_PER_CHUNK=800`、`PARALLEL_TRANSLATIONS=64`、`MAX_PARALLEL_TRANSLATIONS=64`、
  `MAX_HTTP_CONNECTIONS=64`（httpx 池是真上限）、`WRITE_FAILURE_REPORT=true`、
  `DEEPSEEK_DISABLE_THINKING`（`false` 保留思考=max；`true` 关闭）。

## 阶段流程（`work/<slug>/src/` 下的文件约定见 conventions/WORKSPACE.md）

### 1. 词表与风格

- `work/<slug>/glossary/glossary.json`：词表格式见 `templates/glossary.example.json`
  （`{"terms":[{"source","target"}]}`）。`glossary: auto` 时可先用引擎 `--auto-glossary`，但
  **并发下术语表在 job 启动时快照，运行中/resume 修改不生效**——要改就新建 job 或事后
  `translate.py --fix-terms`。
- `work/<slug>/glossary/style.yaml`：从 `templates/style.example.yaml` 改写（含 `rules`、`translation`、
  可选 `refinement`）；或直接用 `templates/zh_technical_natural_order.yaml`。
- **`--custom-instruction` 只接受 `engine/TranslateBooksWithLLMs/Custom_Instructions/` 下的安全文件名**
  （不能带路径分隔符；传绝对路径会被**静默忽略**并打印 `Custom instructions file name ... is invalid`，
  历史 Lustre 会话就因此没生效过）。每次翻译前：
  ```bash
  cp "$BOOK_ROOT/glossary/style.yaml" \
     "$REPO/engine/TranslateBooksWithLLMs/Custom_Instructions/<slug>.yaml"
  # 然后传 --custom-instruction "<slug>.yaml"
  ```
  预置的 `zh_technical_natural_order.yaml` 已在 `Custom_Instructions/` 中可直接用。
- 引擎 `refine` 提示词文学化（"Use synonyms"），技术书不要开 `--refine`。

### 2. 代码保护（prep）

```bash
"$BOOK_PY" "$REPO/skills/book-refine/scripts/prep.py" \
  -i "$BOOK_ROOT/src/book.src.epub" -o "$BOOK_PROTECTED_EPUB" \
  --codemap "$BOOK_CODEMAP" --check
```

- 把 `<pre class="screen|programlisting">`、`<code class="literal|code|prompt|varname">`、
  `<em class="replaceable|lineannotation">` 的**内层 HTML** 换成 `ZQCODE0001ZQ` / `ZQTERM00001ZQ`，
  原文记入 `codemap.json`。
- `--check` 必须输出 `round-trip: identical`（prep+restore 对源 EPUB 字节一致）。这是门禁。

### 3. 结构展平（flatten，可选，仅在源结构破坏双语配对时）

```bash
"$BOOK_PY" "$REPO/skills/book-refine/scripts/flatten.py" \
  -i "$BOOK_PROTECTED_EPUB" -o "$BOOK_FLAT_EPUB"
```

- 适用于 DocBook 式 `versionbox` 等把整节包进一个容器的结构（历史 Lustre 手册 181 个）：展平成一行
  `versionstamp` + 提级的兄弟块，避免引擎按块对齐时中文半段被切碎/整块漏译。
- 不用 flatten 时，翻译输入用 `$BOOK_PROTECTED_EPUB`；用了就用 `$BOOK_FLAT_EPUB`。
- 展平后如需确认结构，可跑 `flatten.py --check`（不通过时人工查看）。

### 4. 翻译（引擎 translate.py）

在 rex pane 中运行（`cd "$REPO/engine/TranslateBooksWithLLMs"`）：

```bash
DEEPSEEK_DISABLE_THINKING=false "$BOOK_PY" translate.py \
  -i "$BOOK_ROOT/src/book.protected.epub" \
  -o "$BOOK_ROOT/src/book.zh-bilingual.epub" \
  --provider deepseek -m deepseek-flash -sl English -tl Chinese \
  --bilingual --parallel "$N" \
  --glossary "$BOOK_ROOT/glossary/glossary.json" \
  --custom-instruction "<slug>.yaml" \
  --failure-report
```

- `--bilingual`：每个源段落后紧跟译文（`bilingual-original` / `bilingual-translation` class，是后续
  review 与 relayout 的数据契约，不能改）。
- 断点续跑：中断后按屏幕提示的 job id 运行 `translate.py --resume <job_id>`；不要重头再来。
- 进度观测：读 `book.zh-bilingual.epub` 旁边的 `*.report.txt` 与日志；用 `bin/bt.py set-stage` 记录
  `--done/--total/--unit chunk`。
- 读 reviewer 覆盖率：`--failure-report` 会写 `<output>.report.txt`，必须无 failed chunks / 无 untranslated。
- `--parallel > 1` 会丢跨 chunk 上下文（引擎帮助明文），术语一致性靠 glossary（job 启动快照 + 每 chunk
  过滤 ≤50 条）。

### 5. 还原代码（restore）

```bash
"$BOOK_PY" "$REPO/skills/book-refine/scripts/restore.py" \
  -i "$BOOK_ROOT/src/book.zh-bilingual.epub" \
  -o "$BOOK_ZH_EPUB" --codemap "$BOOK_CODEMAP"
```

- 输出必须是 `restored N tokens directly` 且**无 `MISSING` 行**（0 丢失；丢了先查引擎输出，不要跳过）。

### 6. 碎片修复（fix_fragments，幂等）

```bash
"$BOOK_PY" "$REPO/skills/book-refine/scripts/fix_fragments.py" "$BOOK_ZH_EPUB" --dry-run
"$BOOK_PY" "$REPO/skills/book-refine/scripts/fix_fragments.py" "$BOOK_ZH_EPUB"
```

- 只处理两类可证实碎片：中文半段以悬空 `所示。` 开头；双语对只剩一个句点。
- 自动备份 `*.pre-fix`；再跑一次应输出 `fragment prefixes removed: 0`（幂等）。

### 7. 漏译回填（fill_gaps，可选但推荐）

```bash
"$BOOK_PY" "$REPO/skills/book-refine/scripts/fill_gaps.py" --dry-run
"$BOOK_PY" "$REPO/skills/book-refine/scripts/fill_gaps.py" \
  -i "$BOOK_ZH_EPUB" -o "$BOOK_ROOT/src/book.zh-bilingual.filled.epub" \
  --glossary "$BOOK_ROOT/glossary/glossary.json" --style "$BOOK_ROOT/glossary/style.yaml" \
  --concurrency "$N" --model deepseek-flash
```

- 行内标签用 `[[n]]` 哨兵保护，sentinel 不齐则不改；输出 `N blocks filled, 0 failed` 为通过。
- 需要 `DEEPSEEK_API_KEY` 在 `engine/.env`（脚本通过 `BOOK_ENV_FILE` 读取）。

### 8. 结构验收（verify）

```bash
"$BOOK_PY" "$REPO/skills/book-refine/scripts/verify.py" "$BOOK_ZH_EPUB"
```

通过标准（详见 `conventions/QUALITY_GATES.md` 阶段 1）：`problems 0`（XML 可解析、`<pre>` 逐字出现、
表行数不减、无残留哨兵）；`low-CJK files` 中每一行都要有人处理或记录 OPEN。

### 8.1 标题/公式邻域污染门禁（必须，翻译后立即跑）

翻译引擎的 chunk/段落边界会在两个地方破坏结构，必须在 refine 阶段发现并修复（不能拖到 relayout）：
1. **上一段尾句粘进下一个标题**：译文侧 `<h1>–<h6>` 出现句号/残句/超长（如
   `…求出最优解。2.3 Black-Litterman …`、`起的累计奖励。8.3 …`）；源侧标题干净。
2. **公式邻域污染**：MathML `<math>` 内被注入中文（汉字/中文标点/中文 `<mtext>`）；译文侧
   `informalEquation` 旁残留扁平化公式纯文本（`w=Σ-11RΠ-11Rp,` 之类）；公式编号被变成正文段落；
   公式前后句子被截断/错位。
3. **整章双语包裹**：body 直接是一个 `div.bilingual-original` + 一个 `div.bilingual-translation`，
   内部只有一个大 `<section>`（c004/c007/c010 这类）；必须在 refine/review 修复或在 relayout 前
   按小节拆对，否则适配器只会生成极少内容。

检查命令（只读报告）：

```bash
"$BOOK_PY" "$REPO/skills/book-review/scripts/audit_structure_contamination.py" \
  --epub "$BOOK_ZH_EPUB" --out "$BOOK_ROOT/audit/structure_contamination.md" \
  --json "$BOOK_ROOT/audit/structure_contamination.json" --strict
```

门禁：`H1/H2/F1/F2/W1` 必须逐条修复或记录 OPEN+证据后才能 `set-stage refine done`；修复脚本要
机械、幂等、留日志（在 EPUB 层改标题边界/清除 MathML 中文/去扁平文本/处理整章包裹），不得手工改
生成器产物。

## 阶段输出（交给 book-review / latex-relayout）

- `work/<slug>/src/book.zh-bilingual.restored.epub`（或 `...filled.epub`）：**双语 EPUB 契约**。
- `work/<slug>/src/codemap.json`、`glossary/glossary.json`、`glossary/style.yaml`。
- 日志：`work/<slug>/logs/translate*.log`；引擎 `*.report.txt` 留在 `src/` 旁。
- 更新 `bin/bt.py set-stage <slug> refine done --done ... --total ... --unit chunk`。

## 陷阱

- 生成器/引擎产物不要手工改；要改就在 EPUB 层做机械、幂等、可证实的脚本（如 fix_fragments）并留日志。
- 杀进程可能导致 EPUB 写入不完整；重跑前检查 zip 完整性。
- `--resume` 复用旧 job snapshot（含旧术语表快照）；改词表后不要指望 resume 生效。
- 不要用 `--refine`（文学化重写）翻技术书。
