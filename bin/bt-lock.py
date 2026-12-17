#!/usr/bin/env python3
"""Portable file lock (macOS has no `flock` binary): fcntl.flock wrapper.

  bt-lock.py run  <lockfile> -- <command...>   run command holding an exclusive lock
  bt-lock.py test <lockfile>                   exit 0 if lock is free (does not hold it)
  bt-lock.py hold <lockfile> -- <command...>   same as run (alias)
"""

from __future__ import annotations

import fcntl
import os
import subprocess
import sys
from pathlib import Path


def lock_path(p: str) -> Path:
    path = Path(p)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(exist_ok=True)
    return path


def try_lock(path: Path):
    fh = open(path, "a+")
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return None
    return fh


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__, file=sys.stderr)
        return 2
    cmd, lock = sys.argv[1], sys.argv[2]
    path = lock_path(lock)
    if cmd == "test":
        fh = try_lock(path)
        if fh is None:
            return 1
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        fh.close()
        return 0
    if cmd in ("run", "hold"):
        args = sys.argv[3:]
        if args and args[0] == "--":
            args = args[1:]
        if not args:
            print("bt-lock: missing command after --", file=sys.stderr)
            return 2
        fh = open(path, "a+")
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            return subprocess.call(args)
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            fh.close()
    print(f"bt-lock: unknown command {cmd}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
