#!/bin/zsh
# Wave gate: defect scan -> provenance -> full rebuild -> log summary.
# Run it from a rex pane; it is the only place a build is allowed.
set -u
ROOT="${BOOK_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
SKILL="$ROOT/src"
PY="${BOOK_PY:-python3}"
mkdir -p "$ROOT/logs"
cd "$ROOT" || exit 1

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

"$PY" "$SKILL/verify_provenance.py" 2>&1 | tail -6

rm -f out/book.pdf
cd tex || exit 1
start=$(date +%s)
timeout 1200 xelatex -interaction=nonstopmode -output-directory=../out book.tex >"$ROOT/logs/gate-build.log" 2>&1
rc=$?
echo "BUILD exit=$rc elapsed=$(( $(date +%s) - start ))s"
echo "ERRORS: $(grep -c '^!' ../out/book.log)"
grep -n '^!' ../out/book.log | head -10
pdffonts ../out/book.pdf 2>/dev/null | awk 'NR>2{print $1}' | sort -u | head -12
pdfinfo ../out/book.pdf 2>/dev/null | grep -E '^Pages'
echo
echo "---- invisible text (white glyph runs) ----"
cd "$ROOT" && "$PY" src/scan_white_text.py out/book.pdf 1 1300 | head -5
echo "OVERFULL >5pt: $(grep -o 'Overfull \\hbox ([0-9.]*pt' ../out/book.log | sed 's/[^0-9.]//g' | awk '$1>5' | wc -l | tr -d ' ')  >8pt: $(grep -o 'Overfull \\hbox ([0-9.]*pt' ../out/book.log | sed 's/[^0-9.]//g' | awk '$1>8' | wc -l | tr -d ' ')"
echo "=================== $(date '+%H:%M:%S') gate end ====================="
