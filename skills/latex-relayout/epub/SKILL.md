> 路由：本文件是 `latex-relayout` 的 **EPUB** 实现路径（`route=epub`）。格式路由与判定见 [`../SKILL.md`](../SKILL.md) 与 `conventions/FORMAT_ROUTING.md`。

## Hard rules

1. **Style first.** Never start the book before the user has accepted a style
   specimen built from real book content (`sample.pdf`), covering every element
   class: cover, title page, chapter opener, section/subsection, bilingual
   paragraph, inline math bitmap, display math, bullet/numbered/nested list,
   numeric table, descriptive table, note box, tip box, code block, figure with
   bilingual caption, index sample, TOC. The accepted specimen is written into
   `STYLE_GUIDE.md`; that file, not the chat log, is the contract.
2. **Long commands run in a rex pane** (`rex split … --focus=false --keep-open`,
   main agent only), including every LaTeX build. Read progress with `rex capture`;
   never `sleep` longer than 30 s. Always `timeout` the build and delete the stale
   PDF first.
3. **Subagents are exempt from rex and must not open any rex pane.** They report
   through their own output only. Subagents never run LaTeX; **`latex-builder` owns
   every build** (`gate.sh` / `final_check.sh`, see 本地落地附录).
4. **Parallelism:** 64 concurrent subagents is the baseline
   (`MAX_PARALLEL=64`). Honour an explicit user override. Count the units
   before you cut the waves: 60 per wave is *not* 64 concurrency.
5. **Verification parallelism.** All verification/audit phases (section verifiers, per-table audit,
   formula visual QA) must launch as many read-only subagents as the concurrency budget allows
   (split ranges into minimal reasonable units; fill the per-book/global slots instead of running
   one verifier serially). `formula-visual-qa` is **not** started proactively: run one round only
   after ordinary gates are unsatisfactory or when the user asks.
6. **No content may be lost.** Every heading, paragraph, list item, table row,
   figure and code block of the source must appear exactly once in the output.
   When in doubt, keep more, not less. A defect of the *source* (missing
   Chinese half, corrupt heading) is logged `OPEN` with evidence, never invented.
7. **Never trust a tool until you have seen it fail.** Every detector in this
   skill was wrong at least once during the real run (see "Traps"); the gate
   only means something once each check has caught a real case.

## Inputs and layout

- `BOOK.epub` — the finished EPUB (bilingual or monolingual).
- Working directory (outside the source repo), e.g. `~/workspace/<slug>-latex/`:

  ```
  src/                 every script of this skill (copy of `skills/latex-relayout/scripts/`), plus gate.sh
  fonts/               PingFangSC-{Regular,Medium,Semibold}.ttf, KaitiSC-*.ttf
  images/              copied + upscaled EPUB images, sizes.json
  build/epub/          unpacked EPUB
  math/                inventory.json, map.json, reviewed_map.json, positions.jsonl,
                       crossrefs.jsonl, provenance_allow.json (hand-verified formula
                       equivalences), images/, tasks/, sheets/, parts/ (formula-extract)
  slices/              one source slice per section + copied briefs (WORKER/VERIFIER/TABLE_AUDIT)
  tex/                 preamble.tex, book.tex, chNN.tex, chNN/secMM.tex, *.issues.md
  tex.baseline/        frozen copy of the generator draft (for per-file diffs)
  tex-zh/              derived Chinese-only edition (make_zh_edition.py)
  out/                 book.pdf, book.log, defects.jsonl, provenance_report.md,
                       white_text_pages.txt, verify/, fixlist/, REPORT.md
  out-zh/              Chinese-only build
  ```

## Phase 0 — environment

```bash
kpsewhich lmroman10-regular.otf     # \mathserif path; the generator resolves it
fc-match "PingFang SC:style=Regular"
```

PingFang and Kaiti have no Bold face and live in `.ttc` files whose first faces
are the HK variants. Extract the simplified faces once and patch the CFF name
so the PDF does not claim `PingFangHK-*`:

```python
from fontTools.ttLib import TTCollection
c = TTCollection("fonts/PingFang.ttc")
for idx, name in [(3, "Regular"), (7, "Medium"), (11, "Semibold")]:
    f = c.fonts[idx]
    f["CFF "].cff.fontNames[0] = f"PingFangSC-{name}"
    f.save(f"fonts/PingFangSC-{name}.ttf")
```

`skills/latex-relayout/templates/preamble.tex` carries two placeholders the generator rewrites when it
rewrites them when copied into `tex/preamble_resolved.tex` (for `epub2tex.py` first `cp "$REPO/skills/latex-relayout/templates/preamble.tex" "$BOOK_ROOT/tex/preamble.tex"`): `FONTDIR/` (→ `../fonts/`) and
`LMDIR/` (→ `$(kpsewhich lmroman10-regular.otf | xargs dirname)`).

## Phase 0.5 — source contamination preflight (mandatory)

Before generating any draft, run:
`"$BOOK_PY" "$REPO/skills/book-review/scripts/audit_structure_contamination.py" --epub "$BOOK_EPUB" --strict`
It must report `H1/H2/F1/F2/W1 = 0` (or every finding accepted as OPEN with evidence). In particular:
no heading may contain a previous paragraph tail; no `<math>` may contain CJK; no flattened formula
text beside `informalEquation`; no whole-chapter `bilingual-original`+`bilingual-translation` wrapper
(c004/c007/c010 pattern). Fix at the EPUB/refine layer before relayout — never let contaminated
headings or broken whole-chapter wrappers into the LaTeX draft.

## Phase 1 — style specimen (one iteration loop with the user)

Follow `STYLE_GUIDE.md` in full. In one paragraph: `ctexbook` 11 pt A4, 2.2 cm
margins, `linespread 1.35`, PingFang SC body, Kaiti SC for `\zhit`, Menlo code,
Computer Modern math with `\mathrm` rebound to Latin Modern Roman, monochrome
text, **all bold and italic emphasis in RGB 8/72/178**, centred unnumbered
headings with the English title in grey beneath, running header = current
section (left) + page number (right), original cover full-bleed, English source
paragraphs 8.4/9.9 pt grey, booktabs tables with bilingual headers and the
caption inside the table, frameless callouts with a 1 pt grey left rule.

Build the specimen from real content, show page images, iterate until "ok", and
write every accepted change back into `STYLE_GUIDE.md`.

Do not proceed to Phase 1.5 without an explicit "ok".

## Phase 1.5 — formulas: bitmaps → LaTeX

The EPUB renders formulas as PNG bitmaps. They are not acceptable output.

**证明结束方块**：证明末尾 `■`/`∎` 用 `\proofend`（`\par\vspace{0.35em}\hfill$\blacksquare$\par`）单独一行居右，
后面不得有 `。`/`.` 等标点；双语版只留一份，禁止 `zhblock/enblock ■`。

**公式编号原生**：有编号的独立公式用 `\begin{equation}\tag{N.M}\label{eq:N.M} … \end{equation}`
（源编号通过 `\tag` 保留，编号由 LaTeX 公式环境排版在右侧），无编号公式用 `\[…\]`；
禁止把 `(3.1)` 作为单独的中文/英文散文段落输出。

**双语公式不重复（仅公式块本身）**：公式与语言无关；对于**独立公式块**（`informalEquation` / display
math），同一双语对（`bilingual-original` + `bilingual-translation`）两侧引用同一张公式位图时，只输出
**一次**真实 LaTeX（优先取原文侧的 `<math altimg>` / display 上下文），丢弃译文侧的扁平 MathML 文本/
重复副本；式号与交叉引用也只保留一次。**含行内公式的散文段落仍必须双语**（正常输出 `zhblock` 中文译文 +
`enblock` 英文原文），不能因为它含 `<math>` 就只留英文原文而丢掉译文。公式预取/审校/回填均按图片
文件名或 sha256 去重，双语的两处出现只是同一公式的两个 occurrence。

**优先复用预取结果**：orchestrator 在 refine/翻译阶段已按 `formula-extract-rewrite` → `formula-review`
预产出 `math/reviewed_map.json` 时，直接校验 `math/review_report.md` 为 `missing 0`、图片哈希与当前 EPUB
匹配，然后 `record_provenance.py`（改前）→ `skills/formula-backfill/scripts/backfill_latex.py` 把 tex 中
`\inlimg{高度}{图片}` 按 `kind` 回填为 `$…$` / `\[…]` → `verify_provenance.py`。只有预取结果不存在/
不完整时才从下面第 1 步重做。

> 脚本副本约定：把 `skills/latex-relayout/scripts/*` 复制到 `$BOOK_ROOT/src/`，所有脚本从
> `$BOOK_ROOT/src/` 运行（脚本以 `__file__` 的 parent.parent 推 `BOOK_ROOT`，直接从仓库路径运行会把
> `tex/ math/ out/` 写进 skill 目录）。以下命令中的 `skills/latex-relayout/scripts/` 请按
> `$BOOK_ROOT/src/` 理解，并 `export BOOK_ROOT=<work>/<slug>`。

1. `python3 "$BOOK_ROOT/src/math_inventory.py" inventory` → `math/inventory.json`;
   `sheets` → contact sheets `math/sheets/sheet_NNN.png`.
2. One vision subagent per sheet writes `math/parts/part_NNN.json`
   (`{"file": {"tex": "...", "kind": "inline|display|text|open|skip"}}`).
   Nothing `inline`/`display` may be skipped; unreadable tiles are `"open"`.
3. `python3 "$BOOK_ROOT/src/math_merge.py"` → `math/map.json`;
   `python3 "$BOOK_ROOT/src/math_inventory.py" apply` rewrites every `\inlimg` into
   `$…$` / `\[…\]` (display uses center+adjustbox `$\displaystyle …$`).
4. **Before** the rewrite, `python3 "$BOOK_ROOT/src/record_provenance.py"` records every
   bitmap occurrence (`math/positions.jsonl`) and every cross reference
   (`math/crossrefs.jsonl`).
5. Gate: `grep -rn '\\inlimg' tex/` empty except `% OPEN(math)` lines;
   `verify_provenance.py` → `formulas missing: 0`.

Formula matching in `verify_provenance.py` is **normalised** (commands, braces,
escapes and punctuation are stripped) because section workers legitimately write
`\binom{n}{k}` for a bitmap that shows a stacked fraction, or `\top` for
`\mathrm{T}`. A hand-verified equivalence goes into `math/provenance_allow.json`
with its reason; the report counts it separately.

## Phase 2 — source slices, then per-section relayout

### 2a. Slices (the content authority for every subagent)

`python3 "$BOOK_ROOT/src/make_slices.py"` → `slices/chNN/secMM.md`, one numbered pair per
source unit (`[n] zh:` / `[n] en:`), tables as `| 中文 / English | … |` rows,
callouts as `DIV NOTE`, and **every formula bitmap annotated in place** from
`math/map.json` as `⟦…⟧` (inline) or `⟦display⟧…⟧`. The annotation is not
optional: a slice without it cost one real formula (`t > 3`) that a worker
could not see and dropped. The script exits non-zero when slice count != section count.

Before the worker/verifier waves, stage the briefs into `$BOOK_ROOT/slices/`
(`wave.js`/`verify.js`/`table_audit.js` read `slices/WORKER_BRIEF.md`,
`slices/VERIFIER_BRIEF.md`, `slices/TABLE_AUDIT_BRIEF.md`):

```bash
cp "$REPO/skills/latex-relayout/templates/"{WORKER_BRIEF,VERIFIER_BRIEF,TABLE_AUDIT_BRIEF}.md \
   "$BOOK_ROOT/slices/"
export BOOK_SKILL_DIR="$REPO/skills/latex-relayout"
```

### 2b. Units

- normal chapter: h1 sections; text before the first section is `sec00.tex`;
- chapter using `heading-2` as sections: split there;
- chapter with no section headings: one unit;
- whole-block chapters (one `bilingual-original` + one
  `bilingual-translation` div): split on their own headings, pair sections by
  index, paragraphs by index only when counts match, otherwise Chinese block
  first and the English block after a `以下为英文原文` marker.

### 2c. One worker per section

Hand out `skills/latex-relayout/templates/WORKER_BRIEF.md` verbatim; it points at `STYLE_GUIDE.md`,
`DEFECTS.md`, the slice, the draft and two reference sections. Deliverables per
section: rewritten `secMM.tex`, `secMM.issues.md` (one line per fix, `OPEN` with
reason for the rest), and `check_defects.py tex/chNN/secMM.tex` → `TOTAL 0`.

Run with `skills/latex-relayout/scripts/wave.js` (`workflow: "<path>/wave.js"`, `args.units`,
`options.globalConcurrencyLimit` above the wave size), **64 units per wave**.
After every wave run `skills/latex-relayout/scripts/gate.sh` in a rex pane: detector → provenance →
rebuild → log summary. Never let a wave start before the previous gate is green.

## Phase 3 — verification (read-only), then fix waves

### 3a. Verify

`skills/latex-relayout/scripts/verify.js` with `args.chapters` → **three read-only reviewers per
chapter** (27 × 3 = 81 concurrent baseline), each with `skills/latex-relayout/templates/VERIFIER_BRIEF.md`.
Verification must launch as many read-only subagents as the concurrency budget allows
(split chapter thirds further when the budget permits; never serialize). Sampling is allowed
for prose, **not for counts**: paragraph pairs, list items, table rows, figures, formulas
and callout bodies are counted mechanically; every `issues.md` claim is checked against the
text; the detector is re-run.

### 3b. Fix

`python3 "$BOOK_ROOT/src/build_fixlist.py"` turns the 81 reports into one brief per file
(`out/fixlist/<chNN-secMM>.md`, primary attribution only: a finding that names
several files belongs to the first), then `skills/latex-relayout/scripts/fix.js` runs a worker per
brief in waves of 64. Workers *reject* findings that are wrong or already
fixed and say so in the log; that is expected and correct.

### 3c. Table audit (run it; it is cheap and it caught the worst bug)

`skills/latex-relayout/scripts/table_audit.js` + `skills/latex-relayout/templates/TABLE_AUDIT_BRIEF.md`: one worker per
section that contains tables, every table compared cell-by-cell against the
slice. On the real book it confirmed that the apparent "missing table content"
was not missing data at all — see "Invisible text" under Traps.

### 3d. Formula rendered-output visual QA (optional, NOT proactive)

Run **only** when ordinary checks are unsatisfactory (formula lint findings / D23–D24 / overfull /
build-log warnings unresolved, or the user reports a visually odd formula) or when the user asks.
Use `skills/formula-visual-qa/epub/SKILL.md`: `prepare_visual_qa.py` renders candidate PDF pages,
then launch as many read-only visual-verifier subagents as the concurrency budget allows (one per
batch, fill 64/128 slots), and gate with `merge_visual_qa.py --strict`. Do not auto-start it in
routine relayout.

## Phase 4 — merge, gate, deliver

`skills/latex-relayout/scripts/gate.sh` is the only build path (rex pane). It runs, in order:

| step | script | must be |
|---|---|---|
| detector | `check_defects.py tex` 输出 `D1–D11/D14/D23/D24`（`D12/D13/D17–D22` 由 Phase 0.5 审计与人工负责，`D15/D16` 由 PDF 检查负责） | 0 in section files (incl. D23/D24 formula layout) |
| formula style lint | `skills/formula-backfill/scripts/lint_formula_style.py --map ... --tex-dir ... --strict` | 0 findings |
| provenance | `verify_provenance.py` | formulas missing 0; cross refs explained |
| rebuild (1 pass) | `xelatex`, `timeout 1200` | exit 0, `grep -c '^!'` = 0 |
| **invisible text** | `scan_white_text.py` | **0 pages** |
| overfull per section | `overfull_by_section.py` | 0 above 8 pt |
| fonts | `pdffonts` | no `PingFangHK` |

`skills/latex-relayout/scripts/final_check.sh` is the delivery run: two passes, page count, fonts,
`Missing character` = 0, overfull table, `book.toc` counts, outline entries
(`pdf_outline.py`), TOC page text. Deliver `out/book.pdf` + `out/REPORT.md`
(numbers above, every accepted limitation with its evidence, the OPEN list).

Mechanical normalisations that are safe to run book-wide between waves:
`normalise_mechanical.py` (double-brace column specs, Chinese cross-reference
spacing) and `break_long_code.py` (`\allowbreak` inside long `\code{}` tokens).
Both have `--dry-run`; run that first.

### Chinese-only edition (optional)

`make_zh_edition.py` derives `tex-zh/` from `tex/`: drops every `enblock`,
blanks the English argument of every bilingual macro, ships a preamble whose
macros skip an empty second argument, and keeps `\code`, `\kw`, `\zhit`, math
and images. Build into `out-zh/`. Never hand-edit `tex-zh/`.

## Traps — every one of these cost time on the real run

| Symptom | Cause | Fix |
|---|---|---|
| 112 tables, 100 errors, build dies at the first table | tabularx (`\TX@get@body`) aborts on any literal `\end{…}` inside the table body; the caption was a `minipage` | `\bitabcaption{zh}{en}` macro defined in the preamble; the table body never contains `\end` or `\par` |
| 39 callouts render as an empty titled box | `box_single()` popped the title pair, which *was* the body | strip the run-in title from the body, never drop the pair; detector class **D14** |
| detector reports 119 D11 on a clean file | `check_defects.py` scanned `out/book.log` when given a single file | per-file runs never read the log; D11 only above 5 pt |
| D10 silently checks nothing | column spec captured with `([^}]*)` yields `@{` → 0 columns | brace-aware spec parsing; ignore `\&`; skip `\multicolumn` rows only when they have no cells |
| 16 "missing" formulas that are present | literal string matching | normalised matching + `provenance_allow.json` |
| one formula really lost | slice did not show formula bitmaps | `⟦…⟧` annotation in `make_slices.py` |
| **tables render with only the first column; numbers and Chinese blank** | colour-stack leak: the text *is* in the PDF, painted `rgb(100%,100%,100%)`; only explicitly coloured text survives; isolation builds are fine | explicit `\color{black}` at every table wrapper, `zhblock`, `codebox`, callout; `\raggedbottom`; **`scan_white_text.py` in the gate** |
| TOC overfull on every line (1027 boxes) | 4-digit page numbers wider than `\@pnumwidth` | `\@pnumwidth 2.6em`, `\@tocrmarg 3.3em` |
| English italics stayed black after the colour hook | `\setmainfont` redefines `\itshape` *after* the preamble body | install the `\bfseries`/`\itshape` hooks in `\AtBeginDocument` |
| a 60-char identifier overflows by 112 pt | unbreakable `\code{}` token | `break_long_code.py` (`\allowbreak` after `-.:` and camel humps) |
| CJK inside `lstlisting` → `Missing character` | Menlo has no CJK glyphs; `\setCJKmonofont` does **not** help (verified) | set the Chinese text as a `zhblock` inside the same `codebox` |
| index pages blank / text layer empty | a 2200-entry regenerated index did not render in the 1200-page build (two renderers, separate font instance tried) | ship without the index and document it, or solve the font issue first |
| reviewer reports "no defects" and a worker is dispatched anyway | fixlist attribution copied a finding to every file it named | primary attribution only |
| worker burns turns on throwaway bash scripts | heredoc quoting | steer it to the read tool + grep; bash only for the detector |
| `PingFangHK` in `pdffonts` | face 0 of the `.ttc` is HK | extract face 3/7/11, patch CFF name |
| `unicode-math` spins XeTeX at 100 % CPU | incompatible with this font setup | never load it; `\mathrm` → Latin Modern |
| English leading silently 18.4 pt | paragraph ended outside the font group | always `\par\endgroup` inside `enblock` |
| `\small中文` swallows the word | control sequence eats the CJK token | `\small{}` or a space |
| stale PDF after a hung build | `pdfinfo` reports xref errors | delete the PDF before rebuilding, keep the `timeout` |

## Scripts (all in `scripts/`)

| script | role |
|---|---|
| `skills/latex-relayout/adapters/epub2tex.py` | draft generator (`gen`, `stats`, `sample`); `docbook2tex.py` and `md2tex.py` also live in `adapters/` |
| `math_inventory.py`, `math_merge.py`, `record_provenance.py`, `verify_provenance.py` | formula pipeline |
| `make_slices.py` | source slices with formula annotation |
| `check_defects.py` | mechanical detector D1–D11/D14/D23/D24 (`--json`) |
| `wave.js`, `verify.js`, `fix.js`, `table_audit.js`, `audit3.js` | subagent waves |
| `build_fixlist.py` | reviewer reports → per-file briefs |
| `normalise_mechanical.py`, `break_long_code.py` | book-wide safe normalisations |
| `gate.sh`, `final_check.sh` | the only build paths (`latex-builder`, non-zero exit on failure; main agent may `tail -f` in a rex pane) |
| `scan_white_text.py`, `overfull_by_section.py`, `pdf_outline.py` | post-build checks |
| `make_zh_edition.py` | Chinese-only derivation (`skills/latex-relayout/adapters/make_zh_edition_units.py` for the DocBook units layout) |
| `rebuild_index.py` | regenerate the index from `Index.xhtml` |

Briefs/templates in `templates/`: `WORKER_BRIEF.md`, `VERIFIER_BRIEF.md`,
`TABLE_AUDIT_BRIEF.md`, `BUILDER_BRIEF.md`, `preamble.tex`.

---

## 本地落地附录（book-translation 仓库）

- **每本书工作目录**：`BOOK_ROOT=book-translation/work/<slug>`；布局 `src/ tex/ tex-zh/ slices/
  images/ math/ out/ logs/ audit/ fonts/`（见 `conventions/WORKSPACE.md`）。执行前把本 skill 的
  `skills/latex-relayout/scripts/*` 与 `skills/latex-relayout/adapters/epub2tex.py` 复制到 `$BOOK_ROOT/src/`
  （`make_slices.py` 需 `import epub2tex`，因此 `epub2tex.py` 必须复制；`docbook2tex.py`/`md2tex.py` 可选）。
- **路径环境**：`export BOOK_ROOT=<work>/<slug>`、`BOOK_SLUG`、`BOOK_PY=<repo>/engine/TranslateBooksWithLLMs/.venv/bin/python`、
  `eval "$(bash <repo>/bin/book-tmp.sh env <slug>)"`（导出 `BOOK_TMP` 与 `TMPDIR`）、
  `BOOK_EPUB=<bilingual epub>`、`BOOK_ENV_FILE=<repo>/engine/TranslateBooksWithLLMs/.env`。
- **脚本硬编码已去掉**：`gate.sh` / `final_check.sh` 用 `BOOK_ROOT`（原 `ML4T_ROOT`），构建日志写
  `$BOOK_ROOT/logs/`（原 `/tmp/ml4t-build.log`、`/tmp/final-*.log`）；生成器 `epub2tex.py` /
  `docbook2tex.py` 读 `BOOK_ROOT`/`BOOK_EPUB`；`md2tex.py` 读 `BOOK_ROOT`（`src/book.{en,zh}.md` → `tex/`）。
- **LaTeX 执行子代理 `latex-builder`**：本仓库新增的唯一可跑 xelatex/gate 的 subagent（brief 见
  `skills/latex-relayout/templates/BUILDER_BRIEF.md`）。worker/verifier/planner 仍禁跑 LaTeX、禁开 rex；每本书同一时刻最多
  1 个 builder（`bin/bt-lock.py run /tmp/book-translation/<slug>/lock/book.lock -- <cmd>`；macOS 无 flock(1)）。builder 写
  `logs/build-passN.log` 与 `out/build-summary.json`，只回传紧凑摘要。主 agent 可另开 rex pane
  `tail -f logs/build-*.log` 给用户看进展。
- **并发**：波次大小 ≤ `work/settings.yaml` 的 `max_subagents_per_book`（默认 64），跨书总量由
  `global_max_subagents`（128）经 `globalConcurrencyLimit` 控制；先数单元再切波（如 239=64/64/64/47）。
- **sleep ≤ 30 秒**：主 agent、所有 subagent、所有脚本单次 sleep 不得超过 30 秒。
- **模型**：全部 subagent 只用 `deepseek-flash`；禁止 `deepseek-pro` / `deepseek-v4-pro`。
- **模板**：`templates/` 下 `preamble.tex`、`WORKER_BRIEF.md`、`VERIFIER_BRIEF.md`、
  `TABLE_AUDIT_BRIEF.md`、`BUILDER_BRIEF.md`。
- **格式扩展位**：`adapters/` 存放 `epub2tex.py`（通用）、`docbook2tex.py`（DocBook）、`md2tex.py`
  （Markdown/PDF 路径，已做路径适配，业务逻辑未改；PDF 等格式端到端支持留待后续）。
