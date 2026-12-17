#!/usr/bin/env python3
"""Count the PDF outline entries (bookmarks) by scanning decompressed objects.

`strings`/`/Outlines` checks fail on xdvipdfmx output because the catalog lives
in a compressed object stream; this walks every stream through zlib instead.
"""
from __future__ import annotations

import re
import sys
import zlib
from pathlib import Path

path = Path(sys.argv[1] if len(sys.argv) > 1 else "out/book.pdf")
data = path.read_bytes()
blobs = [data]
for m in re.finditer(rb"stream[\r\n]+", data):
    start = m.end()
    end = data.find(b"endstream", start)
    if end < 0:
        continue
    chunk = data[start:end].rstrip(b"\r\n")
    try:
        blobs.append(zlib.decompress(chunk))
    except Exception:
        try:  # some object streams carry a trailing byte the strict call rejects
            blobs.append(zlib.decompressobj().decompress(chunk))
        except Exception:
            continue
blob = b"\n".join(blobs)
titles = len(re.findall(rb"/Title", blob))
outlines = blob.count(b"/Outlines")
first = blob.count(b"/First")
print(f"catalog /Outlines: {'present' if outlines else 'MISSING'}  (/First keys: {first})  /Title objects: {titles}")
