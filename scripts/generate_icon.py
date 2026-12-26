"""Generate a crisp obsidian-and-emerald 256x256 PNG-in-ICO desktop icon using only Python stdlib."""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def _render_icon_png(size: int = 256) -> bytes:
    cx = cy = (size - 1) / 2.0
    rows = bytearray()
    corner_r = size * 0.22

    for y in range(size):
        rows.append(0)  # PNG filter type 0
        for x in range(size):
            # Rounded square SDF
            dx = abs(x - cx) - (size / 2.0 - corner_r)
            dy = abs(y - cy) - (size / 2.0 - corner_r)
            sdf = math.hypot(max(dx, 0.0), max(dy, 0.0)) + min(max(dx, dy), 0.0) - corner_r

            if sdf > 1.0:
                rows.extend((0, 0, 0, 0))
                continue

            alpha = int(max(0.0, min(1.0, 1.0 - sdf)) * 255)
            # Obsidian gradient background
            r, g, b = 8, 12, 18
            dist = math.hypot(x - cx, y - cy)

            # Subtle emerald ambient glow near top-center
            glow = max(0.0, 1.0 - math.hypot(x - cx, y - size * 0.28) / (size * 0.65))
            r = int(r + glow * 8)
            g = int(g + glow * 34)
            b = int(b + glow * 24)

            # Crisp 2px outer border
            if -3.0 <= sdf <= 0.5:
                r, g, b = 16, 185, 129

            # Outer futuristic radar ring
            if abs(dist - size * 0.30) <= 5.0:
                r, g, b = 16, 185, 129

            # Inner dashed/segmented telemetry ring
            angle = math.atan2(y - cy, x - cx)
            if abs(dist - size * 0.18) <= 3.5 and (math.sin(angle * 4.0) > -0.2):
                r, g, b = 52, 211, 153

            # Center luminous core dot
            if dist <= size * 0.065:
                r, g, b = 52, 211, 153

            # Speedometer needle pointing up-right (~40 deg)
            nx = x - cx
            ny = -(y - cy)
            proj = nx * 0.766 + ny * 0.643
            perp = abs(-nx * 0.643 + ny * 0.766)
            if 0 <= proj <= size * 0.27 and perp <= 4.0:
                r, g, b = 236, 253, 245

            rows.extend((min(255, r), min(255, g), min(255, b), alpha))

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    compressed = zlib.compress(bytes(rows), level=9)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", compressed)
        + _png_chunk(b"IEND", b"")
    )


def build_ico(output_path: Path | None = None) -> Path:
    dest = output_path or (ROOT_DIR / "assets" / "hireops.ico")
    dest.parent.mkdir(parents=True, exist_ok=True)
    png_bytes = _render_icon_png(256)
    # ICO header (6 bytes) + 1 directory entry (16 bytes) + PNG payload
    header = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack("<BBBBHHII", 0, 0, 0, 0, 1, 32, len(png_bytes), 22)
    dest.write_bytes(header + entry + png_bytes)
    return dest


if __name__ == "__main__":
    out = build_ico()
    print(f"Generated icon: {out}")
