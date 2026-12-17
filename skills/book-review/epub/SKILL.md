> 路由：本文件是 `book-review` 的 **EPUB** 实现路径（`route=epub`）。格式路由与判定见 [`../SKILL.md`](../SKILL.md) 与 `conventions/FORMAT_ROUTING.md`。

# book-review（审校）

对精翻后的**双语 EPUB** 做跨模型评审 → 定位 → 修复 → 复核，并运行只读专项审计 lane。
引擎侧脚本同步自 `engine/TranslateBooksWithLLMs/scripts/`（本 skill 的 `scripts/` 是副本 + 路径适配）。


## 前置环境

```bash
REPO=/Users/shixinwang/workspace/book-translation
export BOOK_ROOT="$REPO/work/<slug>"
export BOOK_PY="$REPO/engine/TranslateBooksWithLLMs/.venv/bin/python"
export BOOK_ENV_FILE="$REPO/engine/TranslateBooksWithLLMs/.env"
eval "$(bash "$REPO/bin/book-tmp.sh" env <slug>)"
export BOOK_SRC_EPUB="$BOOK_ROOT/src/book.src.epub"
```

- 模型硬规则：**只用 flash**（`REVIEW_DEEPSEEK_MODEL=deepseek-flash`、`REVIEW_DEEPSEEK_REASONING_EFFORT=high`）；
  GLM reviewer 仅在用户显式提供 key 且显式要求双评审时才用；**不加 `--reviewer` 时脚本会同时启用两个 reviewer，缺 GLM key 直接报错**，因此默认命令必写 `--reviewer deepseek`。不能替代 flash，更不得用 deepseek-pro。
- 并发：`N=$(bash "$REPO/bin/bt-budget.sh" acquire review 64 96)`，
  `REVIEW_CONCURRENCY_DEEPSEEK="$N" REVIEW_CONCURRENCY_GLM=4`（GLM 若使用，默认 4 避免 429）；结束 `bash "$REPO/bin/bt-budget.sh" release review "$N"`。
- `.env` 键（在 `engine/.env`，不打印值）：`REVIEW_DEEPSEEK_MODEL`、`REVIEW_DEEPSEEK_REASONING_EFFORT`、
  `REVIEW_MAX_TOKENS`、`DEEPSEEK_API_KEY`；可选 `ZAI_API_KEY`/`ZAI_CODING_CN_API_KEY`/`ZAI_ENDPOINT`/`ZAI_MODEL`。
- 长命令（全量 review）仅主 agent 开 rex pane（subagent 不开 rex）；`sleep ≤ 30s` 轮询输出/日志；日志写 `work/<slug>/logs/review*.log`。

## 1. 跨模型评审

### 1a. 输入形态

- **EPUB**（推荐）：`--bilingual-epub <epub>`，脚本按 DOM 找 `bilingual-original` /
  `bilingual-translation`（覆盖 `<li>`/`<td>` 内的对），连续块按 `--passage-chars 1800` 归组为一个评审单元。
- **对齐文本/JSON**：`--source en.txt|json --translation zh.txt|json`。Markdown 书用
  `"$BOOK_PY" "$REPO/skills/book-review/scripts/make_review_dump.py"` 生成
  `work/<slug>/out/{en,zh}.json`（只审段落/列表项散文，公式降级为纯文本）。

### 1b. 运行

```bash
mkdir -p "$BOOK_ROOT/out/review" "$BOOK_ROOT/logs" "$BOOK_ROOT/audit"
"$BOOK_PY" "$REPO/skills/book-review/scripts/review_translation.py" \
  --bilingual-epub "$BOOK_ROOT/src/book.zh-bilingual.filled.epub" \
  --out "$BOOK_ROOT/out/review" \
  --reviewer deepseek \
  2>&1 | tee "$BOOK_ROOT/logs/review.log"
# 小样本自测： --limit 6 --out "$BOOK_ROOT/out/review-smoke"； --self-test
```

- 产物：`report.md`（人读，按 issue/no quote 分组）、`issues.json`（机读）、`calls.jsonl`（journal，可中断续跑：
  只认 `status==ok` 为已完成）。重跑同一 `--out` 会跳过已完成调用。
- `issues.json` 关键字段：`issues[]`（`pair_id, issue_type, severity, source_quote, translation_quote,
  explanation, suggested_fix, reviewers[], confidence`）、`term_drift[]`（确定性：`中文（English）` 括号注
  按英文术语分组，报告一词多译）、`fix_terms[]`（high + suggested_fix 时生成 `{wrong, correct}`）。
- `issue_type`：`omission/addition/semantic_shift/terminology/number_or_unit/referent/word_order/
  punctuation/register/untranslated`；`severity`：`critical/major/minor`；双 reviewer 同 quote 一致为 `high`。
- 模型/并发/耗时参考：806 passages、deepseek-flash effort=high、并发 64、175s。

## 2. 消费 issues（修复链）

先定义本节的路径变量（按实际中间产物名覆盖）：

```bash
export CUR_EPUB="$BOOK_ROOT/src/book.zh-bilingual.filled.epub"
export NEXT_EPUB="$BOOK_ROOT/src/book.zh-bilingual.reviewed.epub"
export LITERAL_EPUB="$BOOK_ROOT/src/book.zh-bilingual.fixed.literal.epub"
export SMART_EPUB="$BOOK_ROOT/src/book.zh-bilingual.fixed.smart.epub"
export FINAL_EPUB="$BOOK_ROOT/src/book.zh-bilingual.repaired.epub"
export RULES="$BOOK_ROOT/out/review/fix_terms.json"
export RULES2="$BOOK_ROOT/out/review/fix_terms2.json"
export TL=Chinese
```

`term_locator.py --rules-out "$RULES"` 可产出 `--fix-terms` 规则文件（或用 `issues.json` 的 `fix_terms`）。

```bash
# (1) 定位：只读生成逐章清单（带源码位置/是否逐字命中）
"$BOOK_PY" "$REPO/skills/book-review/scripts/term_locator.py" \
  --bilingual-epub "$CUR_EPUB" --issues "$BOOK_ROOT/out/review/issues.json" \
  --out "$BOOK_ROOT/out/review/term_locator.md" \
  --types terminology,untranslated --confidence high

# (2) 确定性词替换（literal，不调 LLM；规则格式见 term_locator 输出/fix_terms）
cd "$REPO/engine/TranslateBooksWithLLMs"
"$BOOK_PY" translate.py -i "$CUR_EPUB" -o "$NEXT_EPUB" --fix-terms "$RULES" --fix-terms-mode literal -tl "$TL"

# (3) 目录标签补译（仅补译目录里仍是源语言的 <li><a> 文本；唯一需要 LLM 的一步）
"$BOOK_PY" "$REPO/skills/book-review/scripts/fix_toc_labels.py" -i "$LITERAL_EPUB" -o "$NEXT_EPUB"

# (4) LLM 审计 literal 替换结果（逐句复核，输出新规则文件）
"$BOOK_PY" "$REPO/skills/book-review/scripts/audit_fixes.py" --epub "$NEXT_EPUB" \
  --audit-terms "<替换后的词>" --out-dir "$BOOK_ROOT/out/review/audit"

# (5) smart 模式改命中句 + 句子级补漏
"$BOOK_PY" translate.py -i "$NEXT_EPUB" -o "$SMART_EPUB" --fix-terms "$RULES2" --fix-terms-mode smart -tl "$TL"
"$BOOK_PY" "$REPO/skills/book-review/scripts/apply_sentence_fixes.py" \
  -i "$SMART_EPUB" -o "$FINAL_EPUB" --rules "$RULES2"
```

- `term_drift`：逐条决定——改词表（重新译或后续 `--fix-terms`）/ 接受并记录到 state 的 issue。
- 所有修复都写新文件（`book.zh-bilingual.reviewed.epub` 等），保留上一版本可回溯；修复完重跑小样本 review
  （`--limit 10` 或 ≥10%）确认无新 high-confidence。
- **术语表快照陷阱**：翻译运行中/resume 改 glossary 不生效；修复要么新建 job，要么走上面的 `--fix-terms` 链。

## 2.5 结构污染两阶段机械修复 + 并行验证（强制）

当结构审计发现标题尾句串位、MathML 中文泄漏、扁平公式文本或整章双语包裹时：

1. **Phase 1 — 扫描发现（一次扫描报告全部案例和位置）**
   ```bash
   "$BOOK_PY" "$REPO/skills/book-review/scripts/repair_structure_contamination.py" scan \
     --epub "$CUR_EPUB" --report "$BOOK_ROOT/audit/structure_scan"
   ```
   产出 `structure_scan.md/.json`：每条含 code（HEADING/MATH_CJK/FLAT_EQ/WHOLE/TOC）、文件、id、文本、
   是否可自动切分或 OPEN。主 agent 先向用户汇报清单再修复。
2. **Phase 2 — 修复（写新文件，不覆盖输入；幂等）**
   ```bash
   "$BOOK_PY" "$REPO/skills/book-review/scripts/repair_structure_contamination.py" fix \
     --epub "$CUR_EPUB" --out "$BOOK_ROOT/src/book.zh-bilingual.repaired.epub" \
     --report "$BOOK_ROOT/audit/structure_fix"
   ```
   修复：标题尾句前缀回填到正确前一中文散文段（跳过标题/公式/证毕符）；MathML 内中文先 salvage
   到公式后正文再用原侧 MathML 替换；informalEquation 扁平文本用原侧 MathML 重建；整章包裹拆为逐块
   双语对并保留 section 锚点；TOC 标签清理（图/表标签不误伤）。修后再 `scan`，必须 0 findings。
3. **Phase 3 — 并行 subagents 验证（强制）**
   按章节/范围切分只读验证 subagent（如 15 章 → 每章 1 个 + 1 个 front/back/全局 = 16 个，遵循并发上限）。
   每个 subagent 只写 `$BOOK_ROOT/audit/verify_*.md`，验证：标题干净/编号与源一致；所有前缀落点正确无碎片；
   译文 CJK 多重集守恒（MathML 内中文只允许转移到正文，不得丢字）；math 守恒/无中文/扁平清零/无错配；
   整章拆分块/标题/公式/section id 守恒、href 悬空 0；输出 PASS/FAIL+P1/P2/P3。**P1 全清**才进入 relayout。

## 3. 只读专项审计 lane（subagents）

按维度各派**只读** subagent，并在预算内**尽可能多并行**：lane 较大时拆成多个子范围（如按章/按 1/3 拆分），用满每书 64 / 跨书 128 并发槽，不得只串行跑 7 个 lane。
`toc / figures / code / tables / untranslated / white-text / headings-formulas`
（`white-text` 用 `skills/latex-relayout/scripts/scan_white_text.py`（需已构建的 `out/book.pdf`，relayout 之后运行） 扫 PDF；`headings-formulas` 用
`skills/book-review/scripts/audit_structure_contamination.py --epub <final.epub> --strict`（P1/P2 为门禁；T1 为 summary 不阻塞），检查
标题被上一段尾句污染、MathML 中文泄漏、informalEquation 扁平公式文本、整章双语包裹、重复 id）。
`headings-formulas` 是**必跑 lane**：`H1/H2/F1/F2/W1` 必须全部有处置结论（修复/否决+证据），
否则不得进入 relayout。

- brief 模板：`skills/book-review/templates/AUDIT_BRIEF.md`（只读；每条发现必须带证据：unit 文件+行 / EPUB 文件+引文 /
  PDF 页码+引文；按 P1 读者可见损坏 / P2 内容或版式错误 / P3 外观分级；**先写报告再继续测量**，
  防止中断丢失结论；不确定就写不确定，不猜）。
- 检查工具：`skills/book-review/scripts/epub_mirror_scan.py`（未译/无镜像块）、`skills/book-review/scripts/epub_heading_scan.py`（未译标题）、
  `skills/book-review/scripts/analyze_book.py`（LaTeX 单元里仍有英文正文的块，`$BOOK_TMP/book.txt`）、
  `skills/book-review/scripts/render_untranslated_md.py`（汇总成 `audit/untranslated.md`）。
- 报告落盘 `work/<slug>/audit/*.md`；发现的修复项进修复链或记 state issue。

## 4. 阶段门禁（详见 conventions/QUALITY_GATES.md 阶段 2）

- 评审 `calls.jsonl`：`status==ok` 覆盖全部 passages；失败 0（或已重试并记录）。
- `report.md`、`issues.json`、`term_drift` 已逐条处理（修复或明确否决+理由）。
- 修复后抽样复核通过；审计 lane 报告齐全且每条带证据。
- 更新 `bin/bt.py set-stage <slug> review done ...`。

## 禁止

- subagent 不得写文件（除自己的报告）、不得开 rex、不得跑 LaTeX；修复由主 agent 或 worker 按序写新 EPUB。
- 不直接修改 `work/<slug>/src/book.zh-bilingual.restored.epub`（保留原始 restored 版本，修复产出新文件名）。
