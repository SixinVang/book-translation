#!/bin/zsh
# Final build + delivery checks. Run in a rex pane (it builds twice, ~100 s).
set -u
ROOT="${BOOK_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
PY="${BOOK_PY:-python3}"
mkdir -p "$ROOT/logs"
cd "$ROOT" || exit 1
LOG=out/book.log

echo "================ $(date '+%H:%M:%S') final build ================"
rm -f out/book.pdf
cd tex || exit 1
for pass in 1 2; do
  start=$(date +%s)
  timeout 1200 xelatex -interaction=nonstopmode -output-directory=../out book.tex >"$ROOT/logs/final-pass$pass.log" 2>&1
  rc=$?
  echo "pass $pass: exit=$rc  $(( $(date +%s) - start ))s  errors=$(grep -c '^!' ../$LOG)"
done
cd "$ROOT" || exit 1

echo
echo "---- errors ----"
grep -n '^!' $LOG | head -10

echo
echo "---- page count ----"
pdfinfo out/book.pdf | grep -E '^Pages|^Page size'

echo
echo "---- fonts (no PingFangHK allowed) ----"
pdffonts out/book.pdf | awk 'NR>2{print $1}' | sed 's/^[A-Z]*+//' | sort | uniq -c | sort -rn
echo "PingFangHK occurrences: $(pdffonts out/book.pdf | grep -c PingFangHK)"

echo
echo "---- missing glyphs ----"
grep -c 'Missing character' $LOG
grep -o 'Missing character: There is no .' $LOG | sort | uniq -c | sort -rn | head -10

echo
echo "---- overfull boxes ----"
"$PY" src/overfull_by_section.py | head -20

echo
echo "---- TOC / structure ----"
echo "chapters in book.toc:  $(grep -c '\\contentsline {chapter}' out/book.toc)"
echo "sections in book.toc:  $(grep -c '\\contentsline {section}' out/book.toc)"
echo "subsections in .toc:   $(grep -c '\\contentsline {subsection}' out/book.toc)"
echo "chapter includes:      $(grep -c 'input{ch' tex/book.tex)"
"$PY" src/pdf_outline.py out/book.pdf

echo
echo "---- TOC page text (first 20 lines) ----"
pdftotext -f 7 -l 9 out/book.pdf - 2>/dev/null | sed '/^$/d' | head -20

echo
echo "================ $(date '+%H:%M:%S') done ================"
