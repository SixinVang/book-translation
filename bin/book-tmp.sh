#!/usr/bin/env bash
# Per-book /tmp allocation (spec: conventions/TMP.md).
#   book-tmp.sh init <slug>     create /tmp/book-translation/<slug>/ layout, print path
#   book-tmp.sh path <slug>     print the path (no creation)
#   book-tmp.sh env <slug>      print shell exports (eval "$(book-tmp.sh env <slug>)")
#   book-tmp.sh lock <slug> -- <cmd...>   run command holding the book lock (fatal if busy? no: waits)
#   book-tmp.sh ls              list book tmp dirs and whether locked
#   book-tmp.sh clean <slug>    remove the dir (refuses if a lock is held)
#   book-tmp.sh reap <days>     remove unlocked dirs older than <days> (default 7)
# Locking uses bin/bt-lock.py (fcntl.flock) because macOS has no flock(1).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
BASE="${BOOK_TMP_ROOT:-/tmp/book-translation}"
LOCKER="$HERE/bt-lock.py"

die() { echo "book-tmp: $*" >&2; exit 1; }

cmd="${1:-}"; shift || true

case "$cmd" in
  init)
    slug="${1:?usage: book-tmp.sh init <slug>}"
    dir="$BASE/$slug"
    mkdir -p "$dir"/{unpack,pdf,build,audit,lock}
    : > "$dir/lock/book.lock"
    echo "$dir"
    ;;
  path)
    slug="${1:?usage: book-tmp.sh path <slug>}"
    echo "$BASE/$slug"
    ;;
  env)
    slug="${1:?usage: book-tmp.sh env <slug>}"
    dir="$BASE/$slug"
    mkdir -p "$dir"/{unpack,pdf,build,audit,lock}
    : > "$dir/lock/book.lock"
    printf 'export BOOK_SLUG=%q\n' "$slug"
    printf 'export BOOK_TMP=%q\n' "$dir"
    printf 'export TMPDIR=%q\n' "$dir"
    ;;
  lock)
    slug="${1:?usage: book-tmp.sh lock <slug> -- <command...>}"; shift || true
    [ "${1:-}" = "--" ] && shift
    [ "$#" -gt 0 ] || die "missing command after --"
    dir="$BASE/$slug"; mkdir -p "$dir/lock"
    exec python3 "$LOCKER" run "$dir/lock/book.lock" -- "$@"
    ;;
  ls)
    [ -d "$BASE" ] || { echo "(no $BASE)"; exit 0; }
    for d in "$BASE"/*/; do
      [ -d "$d" ] || continue
      s="free"
      if ! python3 "$LOCKER" test "$d/lock/book.lock" 2>/dev/null; then s="LOCKED"; fi
      printf '%-50s %s\n' "$(basename "$d")" "$s"
    done
    ;;
  clean)
    slug="${1:?usage: book-tmp.sh clean <slug>}"
    dir="$BASE/$slug"
    [ -d "$dir" ] || { echo "absent: $dir"; exit 0; }
    if ! python3 "$LOCKER" test "$dir/lock/book.lock" 2>/dev/null; then
      die "refusing to clean $dir: lock is held"
    fi
    rm -rf "$dir"
    echo "cleaned $dir"
    ;;
  reap)
    days="${1:-7}"
    [ -d "$BASE" ] || exit 0
    find "$BASE" -mindepth 1 -maxdepth 1 -type d -mtime "+$days" | while read -r d; do
      [ -f "$d/lock/book.lock" ] || { echo "skip (no lock file): $d"; continue; }
      if python3 "$LOCKER" test "$d/lock/book.lock" 2>/dev/null; then
        rm -rf "$d"; echo "reaped $d"
      else
        echo "skip (locked): $d"
      fi
    done
    ;;
  *)
    die "unknown command '$cmd' (init|path|env|lock|ls|clean|reap)"
    ;;
esac
