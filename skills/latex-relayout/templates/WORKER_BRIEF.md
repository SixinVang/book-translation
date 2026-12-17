# Section worker brief — LaTeX re-layout of a bilingual (zh/en) book

Working directory: `<BOOK_ROOT>`

You are re-typesetting **one section** of a 27-chapter bilingual technical book
(*Machine Learning for Trading*, zh translation + English source). The LaTeX
draft was produced by a mechanical generator; your job is to turn it into a
finished, hand-quality page.

## Your two files (nothing else)

- `tex/chNN/secMM.tex` — the draft you rewrite in place
- `tex/chNN/secMM.issues.md` — the log you create

Read (do not edit):

- `slices/chNN/secMM.md` — the EPUB source of your section, as numbered pairs
  `[n] zh:` / `[n] en:`. **This is the authority on content.** Formula bitmaps
  are annotated in place as `⟦…⟧` (inline) and `⟦display⟧…⟧` (standalone): that
  LaTeX must appear at that point of the paragraph as `$…$` or `\[…\]`. A
  `⟦…⟧` you cannot find in your `.tex` is a lost formula, not a rewrite.
- `<SKILL_DIR>/STYLE_GUIDE.md`
  — the frozen style contract (fonts, headings, tables, math, spacing)
- `<SKILL_DIR>/DEFECTS.md`
  — the defect catalogue D1–D13 and the mandatory repair for each class
- `tex/ch01/sec01.tex` — reference for the finished idiom (paragraph pairs,
  bullet list with `\bili`, subheading `\bisub`)
- `tex/ch02/sec02.tex` — reference for a table with a bilingual booktabs
  header and a `\bitabcaption` row

## What the output must satisfy

1. **Completeness.** Every `[n]` pair of the slice appears exactly once, in
   order: same paragraphs, same list items and nesting, same table rows and
   cells, same figure, same caption. Never delete content to make a defect
   vanish — move it, merge it, or keep it with a `% TODO` comment and log it.
2. **The generated macros.** Keep them; they are the house style:
   ```latex
   \bisec{N.M}{English title}{中文标题}
   \bisub{}{English subheading}{中文子标题}
   \begin{zhblock}中文段落\end{zhblock}
   \begin{enblock}English source paragraph\end{enblock}
   \begin{itemize}\item \bili{中文条目}{English item}\end{itemize}
   \bifig{file.png}{图 N.M：中文标题}{Figure N.M: English caption}
   \begin{notebox}{中文标题}{English title} … \end{notebox}
   \begin{lstlisting} … \end{lstlisting}
   \kw{term}  \code{identifier}  \zhit{强调}  \screenkw{term}
   ```
   `\zhit` = Chinese emphasis (Kaiti), `\screenkw` = bold lead-in.
3. **Tables** (`xltabular`, booktabs, no vertical rules):
   - header cells `\thcell{中文}{\textbf{English}}`, descriptive cells
     `\tdcell{中文}{English}`; numeric/identical cells appear **once**;
   - caption is the **first row**, via the macro only:
     `\multicolumn{N}{@{}l@{}}{\bitabcaption{表 N.M：中文}{Table N.M: English}}\\ \addlinespace[2pt]`
     A literal `\begin{minipage}`/`\par` inside the table body aborts
     tabularx (`Argument of \TX@get@body has an extra }`) — never emit one;
   - every row has exactly as many `&`-separated cells as the header (D10);
   - column weights `>{\hsize=…\hsize…}X` must keep the total at N (they get
     normalised, but keep them sane), long text columns `\RaggedRight`;
   - nothing may overflow the measure (D11): break long tokens, `\allowbreak`,
     `\url`, `\footnotesize` for wide numeric tables, `adjustbox` for a wide
     formula.
4. **Math.** `$…$` inline, `\[…\]` display (centred, own paragraph). Multi-letter
   names upright (`\mathrm{RV}_d`, `\Pr`, `\log`), `\lvert … \rvert`, sets
   `\{+1,-1\}`, wide formulas inside
   `\begin{adjustbox}{max width=\linewidth}$\displaystyle …$\end{adjustbox}`.
   No `\inlimg` bitmap may survive (D7/D13): transcribe the formula; only a
   genuine non-formula image may stay a bitmap, then keep `% OPEN(math): …`
   with the reason and log it.
5. **Paragraph hygiene.** One Chinese paragraph per `zhblock`, its English
   source in the `enblock` that follows; never both identical (D5); no
   paragraph may start with 的/了 or stop mid-sentence (D3) — merge with the
   neighbouring block of the same language and rewrite the join so the
   sentence is grammatical, without inventing content. No `<TRANSLATION>`
   residue (D6), no whole-paragraph bold (D8), no duplicated container text.
6. **Callouts are content.** Every `DIV NOTE` / `packt_tip` node of the slice
   becomes exactly one `notebox` / `tipbox` with a title **and** a body. An
   empty box is a content loss (D14), never a style choice: restore the zh/en
   paragraph pair from the slice inside the box and leave the run-in label
   (「实现：」/`Implementation:`) out, because the title bar prints it.
7. **Never** touch `preamble.tex`, `preamble_resolved.tex`, `book.tex`,
   `chNN.tex`, other sections, images, or the EPUB build tree.

## Detector gate (mandatory)

```bash
cd <BOOK_ROOT>
python3 src/check_defects.py tex/chNN/secMM.tex   # src/ is a copy of the skill's scripts/
```

It must end with `TOTAL 0 findings in 1 files`. Fix every finding; a finding
you cannot fix is logged as `OPEN` with the reason — then it may remain.

## Log format (`tex/chNN/secMM.issues.md`, English)

```markdown
# chNN/secMM — repair log

- D1 table 3.7, first header cell had swallowed a paragraph → paragraph moved
  below the table, row re-aligned
- D3 「这通常包括」 merged with the following block, join rewritten
- D11 table 12.2 overfull by 61 pt → `\footnotesize` + `\allowbreak` in the
  long path column

OPEN: none
```

## Rules of engagement

- Edit **only** your `.tex` and `.issues.md`. Do not run LaTeX (no `xelatex`,
  no `latexmk`) — the orchestrator owns all builds. **Do not open rex panes.**
- Do not rename or reorder section/subsection headings, and do not change the
  section number in `\bisec`.
- When in doubt about content, keep more rather than less, and log the doubt.
- The book is bilingual: Chinese text and English source are both content, so
  both stay; only the LaTeX around them is rewritten.

## Report back (short)

- `tex/chNN/secMM.tex` rewritten — number of fixes per defect class
- `check_defects.py` result line (`TOTAL 0 findings…`)
- `OPEN` count and one line each
- anything in the source you judged broken upstream
