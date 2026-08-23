#!/usr/bin/env python3
"""Build a minimal valid ICNS file from the checked-in PNG iconset."""
from __future__ import annotations

import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ICONSET = ROOT / "src-tauri" / "icons" / "icon.iconset"
OUTPUT = ROOT / "src-tauri" / "icons" / "icon.icns"

# PNG-backed ICNS types documented by Apple's icon format.
ENTRIES = (
    ("ic07", "icon_128x128.png"),
    ("ic08", "icon_256x256.png"),
    ("ic09", "icon_512x512.png"),
    ("ic10", "icon_1024x1024.png"),
)

chunks = []
for type_code, name in ENTRIES:
    data = (ICONSET / name).read_bytes()
    chunks.append(struct.pack(">4sI", type_code.encode("ascii"), 8 + len(data)) + data)

body = b"".join(chunks)
OUTPUT.write_bytes(struct.pack(">4sI", b"icns", 8 + len(body)) + body)
print(f"Wrote {OUTPUT} ({OUTPUT.stat().st_size} bytes)")
