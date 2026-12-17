#!/usr/bin/env python3
"""Merge math/part_*.json into math/map.json, reporting conflicts."""
import json, glob, sys
from pathlib import Path
R = Path(__file__).resolve().parent.parent / "math"
m = {}
conf = []
for f in sorted(glob.glob(str(R / "part_*.json"))):
    d = json.loads(Path(f).read_text())
    for k, v in d.items():
        if k in m and m[k].get("tex") != v.get("tex"):
            conf.append((k, m[k].get("tex"), v.get("tex"), Path(f).name))
        m[k] = v
(R / "map.json").write_text(json.dumps(dict(sorted(m.items())), indent=1, ensure_ascii=False))
skips = [k for k, v in m.items() if not v.get("tex")]
print(f"entries {len(m)}, parts {len(glob.glob(str(R/'part_*.json')))}, conflicts {len(conf)}, skip {len(skips)}")
for c in conf[:10]:
    print("  conflict", c)
