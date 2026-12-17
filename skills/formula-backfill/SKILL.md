---
name: formula-backfill
description: >-
  Backfill reviewed LaTeX formulas into a LaTeX project, replacing every
  \inlimg{height}{image} bitmap reference (and optional ⟦id⟧ placeholders) with
  real $…$ inline or \[…\] display LaTeX from math/reviewed_map.json. Runs
  mechanically, is idempotent, reports replaced/leftover counts, and flags
  OPEN/skip entries. Use after formula-review and before gate/final build.
---

# formula-backfill（公式 LaTeX 代码回填）

把审校后的 `math/reviewed_map.json` 回填进 `tex/`：所有 `\inlimg{高度}{图片名}` 位图引用按 `kind`
替换成真正的 LaTeX 公式（`$…$` 行内 / `\[…\]` 独立公式），并产出门禁报告。
回填后不再允许公式位图残留（除 `% OPEN(math)` 允许项）。

## 硬规则（book-translation 全局）

- 只用 flash 模型；禁止 pro。
- 本 skill 由独立 **worker subagent**（或主 agent 在 rex pane）执行；worker **不跑 LaTeX**、不打开 rex。
- 只改 `tex/**/*.tex` 中与被分配范围相关的文件；**不手改** `preamble.tex`、`preamble_resolved.tex`、
  `book.tex`、`chNN.tex`（除非映射明确要求且 brief 说明）。
- 若按文件切分并行：同一文件同一时刻只能有一个写者；不得跨范围写文件。
- `/tmp` 只用 `$BOOK_TMP`；`sleep ≤ 30s`。

## 输入 / 输出

```bash
REPO=/Users/shixinwang/workspace/book-translation
export BOOK_ROOT="$REPO/work/<slug>"
export BOOK_SLUG=<slug>
export BOOK_PY="$REPO/engine/TranslateBooksWithLLMs/.venv/bin/python"
eval "$(bash "$REPO/bin/book-tmp.sh" env "$BOOK_SLUG")"
export TMPDIR="$BOOK_TMP"
```

- 输入：
  - `$BOOK_ROOT/math/reviewed_map.json`（来自 `formula-review`；键为 image 或 id，
    每条含 `{image, tex, kind, review_status, ...}`）
  - `$BOOK_ROOT/tex/`
- 输出：
  - 回填后的 `$BOOK_ROOT/tex/**/*.tex`（原位改写；建议先留 `tex.baseline/` 或 git 备份）
  - `$BOOK_ROOT/math/backfill_report.md`
  - `$BOOK_ROOT/math/backfill_positions.jsonl`（每次替换的文件、行号、image、kind）

## 1. 备份与前置检查

```bash
# 若尚未冻结基线（供后续 diff/provenance）
cp -R "$BOOK_ROOT/tex" "$BOOK_ROOT/tex.baseline" 2>/dev/null || true
# 回填前记录位图位置（若使用 latex-relayout 的 provenance 脚本）
"$BOOK_PY" "$BOOK_ROOT/src/record_provenance.py" 2>/dev/null || true
```

检查 `reviewed_map.json`：`review_status` 为 `reject/open` 的条目会被回填脚本跳过并列入报告；
`open/skip/text` 不能自动回填，必须处理（重跑 extract/review 或人工决定）。

## 2. 回填（先 dry-run）

推荐先 dry-run 看统计，再实际写入：

```bash
"$BOOK_PY" "$REPO/skills/formula-backfill/scripts/backfill_latex.py" \
  --tex-dir "$BOOK_ROOT/tex" \
  --map "$BOOK_ROOT/math/reviewed_map.json" \
  --report "$BOOK_ROOT/math/backfill_report.md" \
  --positions "$BOOK_ROOT/math/backfill_positions.jsonl" \
  --dry-run

"$BOOK_PY" "$REPO/skills/formula-backfill/scripts/backfill_latex.py" \
  --tex-dir "$BOOK_ROOT/tex" \
  --map "$BOOK_ROOT/math/reviewed_map.json" \
  --report "$BOOK_ROOT/math/backfill_report.md" \
  --positions "$BOOK_ROOT/math/backfill_positions.jsonl"
```

**公式编号规则（必须）**：有编号的独立公式必须回填进 LaTeX 原生公式环境
`\begin{equation}\tag{N.M}\label{eq:N.M} … \end{equation}`（编号由 `\tag` 生成、位置由 LaTeX 排在右侧），
无编号公式用 `\[…\]`；**禁止**把 `(3.1)` 作为单独的 `zhblock`/`enblock` 散文段落输出。
回填脚本遇到 `\begin{equation}` / `\[…\]` 内的 `\inlimg` 时直接插入纯 LaTeX 内容，不再包 `$…$`/`\[…\]`。

**双语不重复规则（仅独立公式块）**：双语版中独立公式/`informalEquation` 只保留一处。生成器/worker 在
同一双语对中遇到两侧引用同一公式位图时，只输出一次真实 LaTeX（优先原文侧 `<math>`/display 上下文），
丢弃译文侧重复副本与扁平 MathML 文本；回填时若发现同一 `\inlimg`/同一 image 在同一双语对内连续出现
两次，只保留首次出现（优先 display/中文侧）并把多余的那一处删除或标记 `% OPEN(math)`，不要把同一公式
回填成两份。**注意**：含行内公式的散文段落不属于此规则，其中文译文必须保留，不能只为去重而删掉中文段落。

**公式排版规范（house style，回填前必须检查）**：
- 多行公式统一左对齐（或整块居中）`aligned`，每行一个对齐 `&`；**禁止**行首 `&&` 模拟右对齐。
- 条件竖线统一 `\mid`；不得有游离花括号、`\equiv,`、`, \cap \ldots` 等抽取残留。
- 发现 `reviewed_map.json` 某条 `tex` 违反规范时，**改 map 后再回填**，并在 `review_report`/`formula_lint.md` 留痕；不要只改生成后的 `.tex`（否则重生成会复现）。
- 源书笔误只能在上下文能确定时修，并在报告注明原图/原值；不确定标 `open`。

替换规则：
- `\inlimg{<height>}{<image>}`：
  - `kind == inline` → `$<tex>$`
  - `kind == display` 且位于 `\begin{equation}`/`\[…\]` 内 → 直接插入纯 `<tex>`（保持原生公式编号）
  - 其余 `kind == display` → `\[<tex>\]`
  - `kind in (text, open, skip)` / `review_status in (reject, open)` → 跳过并报告
- 可选 `--placeholders`：同时替换 `⟦<image>⟧` / `⟦display⟧<image>⟧` 占位符；
- 默认跳过 `preamble*.tex`、`book.tex`、`sample.tex`；`--all-files` 可覆盖；
- 脚本幂等：第二次运行替换数应为 0。

## 3. 并行切分（大项目可选）

若 `tex/` 文件很多（如按章 `chNN/` 或 `units/`），主 agent 可按**文件/章**切分为多个 worker
subagent（每波 ≤ `work/settings.yaml` 并发上限），每个 subagent：
- 只处理分配到的文件列表；运行同一脚本的 `--only-files a.tex,b.tex`（或 `--only-glob`）；
- 只写这些 `.tex` 文件与自己的局部报告 `math/backfill_parts/part_NNN.md`；
- 不开 rex、不跑 LaTeX、不改其他章节。
文件少时由单个 worker subagent 一次完成即可；机械脚本优先，避免手工改写。

## 4. 回填门禁

回填后必须检查（由执行者或主 agent）：

```bash
# 1) 不应再有 \inlimg（除非同一行/上一行有 % OPEN(math) 说明）
grep -rn '\\inlimg' "$BOOK_ROOT/tex" || true
# 2) 公式排版 lint（map + tex 都要过）
"$BOOK_PY" "$REPO/skills/formula-backfill/scripts/lint_formula_style.py" \
  --map "$BOOK_ROOT/math/reviewed_map.json" \
  --tex-dir "$BOOK_ROOT/tex" --strict \
  --report "$BOOK_ROOT/math/formula_lint.md"
# 3) 确定性缺陷检测（如 latex-relayout 的 check_defects.py，含 D23/D24 公式排版）
"$BOOK_PY" "$BOOK_ROOT/src/check_defects.py" "$BOOK_ROOT/tex" 2>/dev/null || true
# 4) provenance 核对（若使用）
"$BOOK_PY" "$BOOK_ROOT/src/verify_provenance.py" 2>/dev/null || true
```

通过标准：
- `backfill_report.md` 中 `replaced` 覆盖 map 中所有可回填条目；`unresolved` 逐条列出且有理由；
- 残留 `\inlimg` 0 条（或仅 `% OPEN(math)` 允许项并记 OPEN）；
- `tex.baseline/` 与当前 `tex/` 的 diff 只应出现在公式替换处（不毁段落/表格）；
- `lint_formula_style.py --strict` findings 0（或逐条 OPEN 记入报告）；
- 不触发 `check_defects.py` 新缺陷（尤其 D23/D24 公式排版）；不出现 `Missing character`（后续构建时检查）。

## 5. 交接

- 回填结果交给 `latex-relayout` 的 gate/`latex-builder` 构建（本 skill 不跑 xelatex）。
- 将替换统计、未决条目、残留 `\inlimg` 写入 `state.json` 的 issue/notes，并更新 `progress.md`。

## 禁止

- 不允许把 `open/reject/skip` 条目强行回填成猜测公式。
- 不允许多个 subagent 同时写同一 `.tex` 文件。
- 不跑 LaTeX、不开 rex（subagent）；不回填到 `tex.baseline/`。
