# Defect catalogue — what a subagent must catch before it is done

Every section task is **not** finished when the LaTeX compiles. The section is
finished when a scan of its own file returns no open finding and every finding
that was fixed is written to its log.

Mechanical detector: `scripts/check_defects.py tex --json`
(one JSON line per finding: `class`, `file`, `line`, `evidence`, `fix`).
Run it on a *directory* for the book and on a *single file* for a section; the
single-file form never reads the build log, so a clean section is `TOTAL 0`.

Two more classes exist only in the built PDF and are caught by the gate, not by
the detector on sources:

| # | Symptom in the PDF | Check | Repair |
|---|---|---|---|
| **D15** | table or code text present in `pdftotext` but blank on the page (only coloured text visible) | `scripts/scan_white_text.py out/book.pdf` counts glyph runs painted `rgb(100%,100%,100%)` per page | a colour-stack leak: set `\color{black}` at the start of every table wrapper, `zhblock`, `codebox` and callout body (preamble) — never fix this per section |
| **D16** | a long identifier or URL protrudes into the margin | `scripts/overfull_by_section.py` attributes every `Overfull \hbox` above 5 pt to its section | `break_long_code.py` (adds `\allowbreak` after `-.:` and camel humps), column weights, or `\footnotesize` for that table |

## The classes

| # | Symptom in the LaTeX / PDF | Root cause (usually upstream) | Repair |
|---|---|---|---|
| **D1** | one table cell contains a whole paragraph (Chinese > 90 chars, > 3× the English side) | the EPUB interleaver shifted the translation one cell to the right, so a body paragraph landed in `<th>/<td>` | move the paragraph out of the table, place it before/after the table in reading order, keep the cell as data; then fix the row alignment |
| **D2** | caption starts with a leaked sentence: 「成交量不平衡表 3.7：…」 | caption text concatenated with the tail of the previous paragraph | cut everything before `表 X.Y` / `图 X.Y`; keep the caption attached to its table/figure |
| **D3** | paragraph starts with 的/了 or ends mid-sentence (「这通常包括」「但在路径如何到达那里」) | translation chunking split a sentence across two blocks | merge with the neighbouring block of the same language, rewrite the join so the sentence is grammatical; never invent content |
| **D4** | a 300+ character “cell” | same as D1, different table | split back into paragraphs |
| **D5** | zh and en block are identical (URL, ticker, number) | the source repeats the string on both sides | keep one copy |
| **D6** | literal `<TRANLATION>` / `<TRANSLATION>` in the text | failed translation run left the wrapper | strip |
| **D7** | `\inlimg{…}` survives in the output | formula bitmap not transcribed | transcribe to LaTeX (`$…$` inline, `\[…\]` display); if truly unreadable, keep the bitmap **and** a `% TODO(math)` comment, and log it |
| **D8** | a whole paragraph is bold | `<strong>` from a table header/heading leaked onto the spilled paragraph | remove the wrapper, keep normal weight |
| **D9** | section file has only a heading | chapter/section split lost the body | recover from the source; if the source really is empty, log it |
| **D10** | a table row's `&` count ≠ the header's | shifted/merged cells | rebuild the row to match the header, or merge the header cells |
| **D11** | `Overfull \hbox` / table wider than the measure | long token, unbreakable URL, wide formula | add breaks, `\allowbreak`, `\url`, `adjustbox`, or reduce the font of that table |
| **D12** | figure/table caption lost, or two captions for one object | caption pair consumed twice | keep exactly one caption, zh + en |
| **D13** | `% OPEN(math): file` marker next to a bitmap | the transcriber could not read the tile | resolve the formula (12× upscale, context sentence) and replace the bitmap; only a real non-formula image may stay as a bitmap, and then the marker says why |
| **D14** | a `notebox` / `tipbox` with nothing between `\begin{…}` and `\end{…}` | the generator consumed the box's only pair as its title, so the body was dropped | restore the zh/en body from the source slice inside the box; the run-in label stays in the title bar only |
| **D17** | equation number `(3.1)` appears as a separate `zhblock`/`enblock` prose paragraph instead of beside the formula | generator/flatten treated `<span class="equationNumber">` as text | wrap the display formula in `\begin{equation}\tag{3.1}\label{eq:3.1} … \end{equation}` and delete the standalone number paragraph; unnumbered display formulas use `\[…\]` |
| **D20** | a section heading contains the previous paragraph's tail (`…求出最优解。2.3 Black-Litterman…`) or starts with a fragment (`起的…`) | translation chunk boundary glued prose into the next `<h*>` | split the heading at the section number, move/repair the sentence in the preceding block; add a detector check so it cannot enter relayout |
| **D21** | MathML/`informalEquation` neighborhood pollution: CJK or Chinese punctuation inside `<math>`, flattened raw formula text beside an equation (`w=Σ-11RΠ-11Rp,`), or formula number as prose | translation touched MathML / interleaver duplicated raw text | clear CJK/mtext from `<math>`, delete flattened text, emit formula once with native numbering, keep prose bilingual |
| **D22** | body is a single bilingual-original + bilingual-translation pair wrapping a whole chapter with one large `<section>` (c004/c007/c010 pattern) | source container shape made engine wrap the entire chapter | split the chapter into per-heading/per-section pairs before relayout or handle explicitly; do not emit only the first block |
| **D19** | proof-end square appears left-aligned, duplicated, or with punctuation (`■。`, `■.`) | source marker `■`/`∎` rendered as an ordinary `zhblock`/`enblock` paragraph | replace with `\proofend` (one copy, `\hfill$\blacksquare$` on its own line), strip any trailing punctuation after the square |
| **D18** | the same display formula appears twice (zh + en) in the bilingual edition | bilingual pair rendered both sides of an `informalEquation` / display math | emit the formula once (prefer original side / display context), drop the duplicate and flattened MathML text; prose paragraphs with inline math stay bilingual |
| **D23** | multi-line formula is ragged-left (leading `&&` in `aligned` imitating source right-alignment), or contains stray `\equiv,` / `, \cap \ldots` | transcriber/reviewer copied source right-justification or extraction residue verbatim | re-layout as normal left-aligned/centred `aligned` (one leading `&` per row), use `\mid`, remove stray punctuation; fix `reviewed_map.json` and re-backfill, not only the `.tex` |
| **D24** | display formula has unbalanced unescaped `{ }` (stray brace from extraction) | formula image/JSON transcription left a free brace | balance/remove the stray brace, verify against the source image; fix `reviewed_map.json` then re-backfill |

## Rules

1. **Never delete content** to make a defect disappear. Move it, merge it, or
   keep it with a `% TODO` marker.
2. **Log every fix** in `tex/chNN/secMM.issues.md`:
   ```markdown
   - D1 table 3.7 first header cell had swallowed a body paragraph → paragraph
     moved below the table, row cells shifted back by one
   - D3 「这通常包括」 merged with the following block, join rewritten
   ```
   Use the class id, a one-line description, and what you did.
3. **Unfixable defects** are logged as `OPEN` with the reason; the chapter
   verifier and the final gate will pick them up.
4. After editing, re-run the detector on *your file only* until it is clean
   (or every remaining line is logged as OPEN).
5. Verification (phase 3) reruns the detector on the whole chapter and
   cross-checks that each logged fix is actually present in the text.
