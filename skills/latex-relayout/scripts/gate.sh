#!/bin/zsh
# Wave gate: defect scan -> formula lint -> provenance -> full rebuild -> log/hygiene summary.
# Only latex-builder (or the main agent in a rex pane, with timeout) runs this; exits non-zero on any failure.
set -u
ROOT="${BOOK_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
SKILL="$ROOT/src"
PY="${BOOK_PY:-python3}"
mkdir -p "$ROOT/logs" "$ROOT/out"
cd "$ROOT" || exit 1
FAIL=0

echo "=================== $(date '+%H:%M:%S') gate start ==================="

"$PY" "$SKILL/check_defects.py" tex --json > out/defects.jsonl 2>/dev/null
"$PY" - <<'PY'
import json, collections, pathlib
rows = [json.loads(l) for l in pathlib.Path('out/defects.jsonl').read_text().splitlines() if l.strip()]
per = collections.Counter(r['class'] for r in rows)
files = collections.Counter(r['file'] for r in rows if r['file'].startswith('tex/'))
print("DEFECTS:", dict(sorted(per.items())), "total", len(rows), "in", len(files), "section files")
for f, n in files.most_common(15):
    print("   ", n, f)
PY
if [ -s out/defects.jsonl ]; then
  echo "GATE-FAIL: defects.jsonl non-empty"
  FAIL=1
fi

echo "---- formula style lint ----"
if [ -f math/reviewed_map.json ]; then
  "$PY" "$SKILL/lint_formula_style.py" --map math/reviewed_map.json --tex-dir tex --strict \
    || { echo "GATE-FAIL: lint_formula_style --strict"; FAIL=1; }
elif [ -f "$ROOT/skills/formula-backfill/scripts/lint_formula_style.py" ]; then
  "$PY" "$ROOT/skills/formula-backfill/scripts/lint_formula_style.py" --tex-dir tex --strict \
    || { echo "GATE-FAIL: lint_formula_style --strict"; FAIL=1; }
else
  echo "WARN: lint_formula_style.py not staged in $SKILL; formula lint skipped"
fi

echo "---- provenance ----"
"$PY" "$SKILL/verify_provenance.py" 2>&1 | tail -6
if [ -f out/provenance_report.md ]; then
  if ! grep -q 'formulas missing: \*\*0\*\*' out/provenance_report.md; then
    echo "GATE-FAIL: provenance formulas missing"
    FAIL=1
  fi
else
  echo "GATE-FAIL: out/provenance_report.md missing"
  FAIL=1
fi

rm -f out/book.pdf out/book.log
cd tex || exit 1
start=$(date +%s)
timeout 1200 xelatex -interaction=nonstopmode -output-directory=../out book.tex >"$ROOT/logs/gate-build.log" 2>&1
rc=$?
echo "BUILD exit=$rc elapsed=$(( $(date +%s) - start ))s"
if [ "$rc" -ne 0 ] || [ ! -f ../out/book.pdf ] || [ ! -f ../out/book.log ]; then
  echo "GATE-FAIL: build failed or missing out/book.pdf / out/book.log"
  FAIL=1
fi
ERRORS=0
if [ -f ../out/book.log ]; then
  ERRORS=$(grep -c '^!' ../out/book.log)
  echo "ERRORS: $ERRORS"
  grep -n '^!' ../out/book.log | head -10
fi
if [ "$ERRORS" -ne 0 ]; then
  echo "GATE-FAIL: xelatex errors"
  FAIL=1
fi
pdffonts ../out/book.pdf 2>/dev/null | awk 'NR>2{print $1}' | sort -u | head -12
if pdffonts ../out/book.pdf 2>/dev/null | grep -q PingFangHK; then
  echo "GATE-FAIL: PingFangHK font leaked"
  FAIL=1
fi
pdfinfo ../out/book.pdf 2>/dev/null | grep -E '^Pages'
echo
echo "---- invisible text (white glyph runs) ----"
WHITE=$("$PY" "$SKILL/scan_white_text.py" ../out/book.pdf 1 1300 2>/dev/null | head -5)
echo "$WHITE"
if echo "$WHITE" | grep -qiE '[1-9][0-9]* *page|white'; then
  # scan_white_text prints its own summary; treat any reported white-text page as failure
  if ! echo "$WHITE" | grep -qE '(^|[^0-9])0( |$|page)'; then
    echo "GATE-FAIL: white text detected"
    FAIL=1
  fi
fi
if [ -f ../out/book.log ]; then
  OVER5=$(grep -o 'Overfull \\hbox ([0-9.]*pt' ../out/book.log | sed 's/[^0-9.]//g' | awk '$1>5' | wc -l | tr -d ' ')
  OVER8=$(grep -o 'Overfull \\hbox ([0-9.]*pt' ../out/book.log | sed 's/[^0-9.]//g' | awk '$1>8' | wc -l | tr -d ' ')
  echo "OVERFULL >5pt: $OVER5  >8pt: $OVER8"
  if [ "$OVER8" -gt 0 ]; then
    echo "GATE-FAIL: overfull >8pt"
    FAIL=1
  fi
  if [ -f "$SKILL/overfull_by_section.py" ]; then
    "$PY" "$SKILL/overfull_by_section.py" | head -12
  fi
fi
if [ "$FAIL" -ne 0 ]; then
  echo "=================== $(date '+%H:%M:%S') gate FAILED ====================="
  exit 1
fi
echo "=================== $(date '+%H:%M:%S') gate passed ====================="
