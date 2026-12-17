#!/usr/bin/env bash
# Global cross-book concurrency budget (spec: conventions/RUNTIME_RULES.md §并发).
#   bt-budget.sh acquire <stage> <want> <cap>   reserve up to <want> slots, print granted N
#   bt-budget.sh release <stage> <n>            return <n> slots
#   bt-budget.sh status  <stage> [cap]          print "used cap"
#   bt-budget.sh reset   <stage>                reset used to 0
# Stages: translate | review | subagents
set -euo pipefail
BASE="${BOOK_TMP_ROOT:-/tmp/book-translation}"
DIR="$BASE/.budget"
mkdir -p "$DIR"

cmd="${1:-}"; shift || true

case "$cmd" in
  acquire)
    stage="${1:?stage}"; want="${2:?want}"; cap="${3:?cap}"
    python3 - "$DIR" "$stage" "$want" "$cap" <<'PY'
import fcntl, sys, pathlib
d = pathlib.Path(sys.argv[1]); stage = sys.argv[2]
want, cap = int(sys.argv[3]), int(sys.argv[4])
lock = open(d / f"{stage}.lock", "a+"); fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
usedf = d / f"{stage}.used"
try:
    used = int(usedf.read_text().strip() or 0)
except Exception:
    used = 0
grant = max(0, min(want, cap - used))
usedf.write_text(str(used + grant))
fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
print(grant)
PY
    ;;
  release)
    stage="${1:?stage}"; n="${2:?n}"
    python3 - "$DIR" "$stage" "$n" <<'PY'
import fcntl, sys, pathlib
d = pathlib.Path(sys.argv[1]); stage = sys.argv[2]; n = int(sys.argv[3])
lock = open(d / f"{stage}.lock", "a+"); fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
usedf = d / f"{stage}.used"
try:
    used = int(usedf.read_text().strip() or 0)
except Exception:
    used = 0
usedf.write_text(str(max(0, used - n)))
fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
PY
    ;;
  status)
    stage="${1:?stage}"; cap="${2:-?}"
    used=$(cat "$DIR/$stage.used" 2>/dev/null || echo 0)
    echo "used=$used cap=$cap stage=$stage"
    ;;
  reset)
    stage="${1:?stage}"
    echo 0 > "$DIR/$stage.used"
    ;;
  *)
    echo "usage: bt-budget.sh acquire <stage> <want> <cap> | release <stage> <n> | status <stage> [cap] | reset <stage>" >&2
    exit 2
    ;;
esac
