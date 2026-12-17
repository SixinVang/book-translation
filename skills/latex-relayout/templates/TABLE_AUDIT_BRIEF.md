# Table audit brief — one section per subagent

Working dir: `<BOOK_ROOT>`

A rendering bug made table text invisible on 97 pages (now fixed globally). The
source tables were never checked cell-by-cell afterwards, so your job is to verify
**every table in your section** against the source slice and repair what is
missing, misplaced or misaligned.

## Your unit

Your task text names `tex/chNN/secMM.tex`. Work on that file and its
`tex/chNN/secMM.issues.md` only.

## What to do, table by table

1. In the `.tex`, find every `\begin{xltabular}` … `\end{xltabular}` block. Count
   its tables; expect the number in your task text.
2. In `slices/chNN/secMM.md`, find the same tables (they appear as `[n] node:`
   with lines like `| 中文 / English | 数据 | … |`, and the caption pair).
3. Compare **row by row and cell by cell**:
   - the header row: every column of the source has a header here, bilingual
     (`\thcell{中文}{\textbf{English}}`), in the same order;
   - the body rows: same number of rows, same order, same values; a numeric cell
     that exists in the source must exist here — an empty cell in the source is
     the only acceptable empty cell here;
   - descriptive cells: `\tdcell{中文}{English}`; a cell that is identical on both
     sides appears **once** (no `\tdcell{x}{x}`), a purely numeric cell stays bare;
   - every row has exactly as many `&`-separated cells as the header;
   - the caption is the first row of the table, one `\bitabcaption{zh}{en}` pair,
     and no caption is repeated in the body text.
4. Fix what is wrong with minimal edits: restore missing cells from the slice,
   split values that were merged into one cell, merge values that were split,
   re-align a shifted row. **Never invent data**; when the slice has no value for
   a cell, leave it empty (that is the source's own gap) and say so in the log.

## Rules

- Do not run LaTeX. Do not open rex panes. Do not touch the preamble or other files.
- Every change goes into `tex/chNN/secMM.issues.md` as one line:
  `- table N.M: <what was wrong> → <what you did>`; unfixable gaps as `OPEN:` with a reason.
- Finish with `python3 src/check_defects.py tex/chNN/secMM.tex` — it must print
  `TOTAL 0 findings in 1 files`.

## Report

`tables checked | rows compared | cells restored | rows re-aligned | OPEN` plus a
one-line note per table you actually changed.
