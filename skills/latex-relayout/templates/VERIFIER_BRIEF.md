# Chapter verification brief (phase 3) — read-only

Working directory: `<BOOK_ROOT>`

You are verifying **one third of one chapter** of a bilingual (zh/en) LaTeX book
that has just been re-typeset section by section. You do **not** edit anything:
you report. The orchestrator applies fixes.

## Your unit

Your task text names `chNN` and the exact list of section files in your third
(e.g. `tex/ch07/sec02.tex tex/ch07/sec03.tex`). Work only on those files plus
`tex/chNN.tex` (the chapter include file) and the `issues.md` logs of those
sections.

## What to check, in this order

1. **Content corresponds to the source.** For each of your sections read
   `slices/chNN/secMM.md` (numbered pairs; `⟦…⟧` / `⟦display⟧…⟧` are formulas)
   and the `.tex`, and confirm:
   - every `[n]` pair appears exactly once, in order;
   - each Chinese paragraph has its English source right after it (or the
     documented `以下为英文原文` block for the whole-block chapters 8/25);
   - list items, table rows/cells, figure captions, callout bodies all present;
   - every `⟦formula⟧` of the slice exists as `$…$` / `\[…\]` in the `.tex`.
   Sampling is not enough for the mechanical part: these are exact-count checks
   you can do with a small Python script. Use one.
2. **The detector is clean.** Run
   `python3 src/check_defects.py tex/chNN/secMM.tex` for each of your sections;
   every finding must either be gone or be logged as `OPEN` with a reason in
   that section's `issues.md`.
3. **The log tells the truth.** For every line of `tex/chNN/secMM.issues.md`
   that claims a repair, find the repaired text in the `.tex`. A logged fix
   that is not in the text is itself a defect.
4. **Layout sanity that a detector cannot see.** Look for: a table whose rows
   have fewer cells than its header, a caption detached from its table/figure,
   a paragraph that starts mid-sentence (的/了/,), a callout with an empty body,
   a formula set as prose, `<TRANSLATION>`-style residue, doubled punctuation
   (`。。`, `，，`, `).`), stray `%`/`&`/`_` outside macros, unbalanced braces or
   environments.

## Rules

- **Read-only.** Do not edit `.tex`, `.issues.md` or anything else. Do not run
  LaTeX (no `xelatex`, no `latexmk`); the build belongs to the orchestrator.
- **Do not open rex panes.**
- Sampling is allowed for prose wording, but not for counts: count paragraphs,
  list items, table rows, figures, formulas and callout bodies mechanically.
- Judge content against the slice, never against your own knowledge of the book.
  If the slice itself looks broken (a sentence that ends mid-way, a missing
  Chinese half), that is an upstream finding: report it, do not "fix" it.

## Report format (short, factual)

```markdown
## chNN third-K — <first..last section>

| item | slice | tex | verdict |
|---|---|---|---|
| sections | 3 | 3 | ok |
| paragraph pairs | 71 | 71 | ok |
| list items | 24 | 24 | ok |
| table rows | 12 | 11 | MISMATCH chNN/secMM table N.M |
| figures | 2 | 2 | ok |
| formulas | 18 | 18 | ok |
| callout bodies | 3 | 3 | ok |

detector: 0 findings in 3 files
issues.md claims: 22 checked, 22 present, 0 missing

defects (file:line, one line each):
- tex/chNN/secMM.tex:123 table row has 3 cells, header has 4

OPEN items: 2 (list them with the section)
```

Return that table plus the defect list. No prose beyond it.
