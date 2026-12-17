#!/usr/bin/env python3
"""Extract the simplified-Chinese faces from macOS PingFang.ttc / Kaiti.ttc.

The collection's first faces are the HK variants and XeTeX would embed
`PingFangHK-*`; we extract faces 3/7/11 (PingFang SC Regular/Medium/Semibold)
and 0/3 (Kaiti SC Regular/Bold) and patch the CFF name.

Usage:
    python3 skills/prepare-env/scripts/extract_fonts.py            # locate + report
    python3 skills/prepare-env/scripts/extract_fonts.py --write    # write fonts/*.ttf
    python3 skills/prepare-env/scripts/extract_fonts.py --write --pingfang PATH --kaiti PATH
"""

from __future__ import annotations

import argparse
import glob
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
OUT = REPO / "fonts"

PINGFANG_FACES = [(3, "Regular"), (7, "Medium"), (11, "Semibold")]
KAITI_FACES = [(0, "Regular"), (3, "Bold")]


def find_pingfang() -> Path | None:
    cands = ["/System/Library/Fonts/PingFang.ttc"]
    cands += sorted(glob.glob(
        "/System/Library/AssetsV2/com_apple_MobileAsset_Font*/**/PingFang.ttc",
        recursive=True))
    for c in cands:
        if Path(c).exists():
            return Path(c)
    return None


def find_kaiti() -> Path | None:
    cands = ["/System/Library/Fonts/Supplemental/Kaiti.ttc",
             "/System/Library/Fonts/Kaiti.ttc",
             "/Library/Fonts/Kaiti.ttc"]
    cands += sorted(glob.glob(
        "/System/Library/AssetsV2/com_apple_MobileAsset_Font*/**/Kaiti.ttc",
        recursive=True))
    for c in cands:
        if Path(c).exists():
            return Path(c)
    return None


def extract(ttc: Path, faces: list[tuple[int, str]], prefix: str) -> list[str]:
    from fontTools.ttLib import TTCollection

    coll = TTCollection(str(ttc))
    written = []
    for idx, name in faces:
        if idx >= len(coll.fonts):
            print(f"  ! {ttc.name}: face {idx} missing", file=sys.stderr)
            continue
        font = coll.fonts[idx]
        try:
            font["CFF "].cff.fontNames[0] = f"{prefix}-{name}"
        except Exception:  # noqa: BLE001
            pass
        dst = OUT / f"{prefix}-{name}.ttf"
        font.save(str(dst))
        written.append(dst.name)
        print(f"  wrote fonts/{dst.name}")
    return written


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--pingfang", default=None)
    ap.add_argument("--kaiti", default=None)
    args = ap.parse_args()

    pf = Path(args.pingfang) if args.pingfang else find_pingfang()
    kt = Path(args.kaiti) if args.kaiti else find_kaiti()
    print(f"PingFang: {pf}")
    print(f"Kaiti:    {kt}")
    have = [f for f in [
        "PingFangSC-Regular.ttf", "PingFangSC-Medium.ttf", "PingFangSC-Semibold.ttf",
        "KaitiSC-Regular.ttf", "KaitiSC-Bold.ttf",
    ] if (OUT / f).exists()]
    print(f"already in fonts/: {', '.join(have) or 'none'}")
    if not args.write:
        print("dry run — pass --write to extract")
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    if pf:
        extract(pf, PINGFANG_FACES, "PingFangSC")
    else:
        print("! PingFang.ttc not found", file=sys.stderr)
    if kt:
        extract(kt, KAITI_FACES, "KaitiSC")
    else:
        print("! Kaiti.ttc not found", file=sys.stderr)
    return 0 if (pf and kt) else 1


if __name__ == "__main__":
    raise SystemExit(main())
