"""Generate the PWA PNG icons (pure Python, no dependencies). Run: python scripts/make_icons.py"""

import struct
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "src" / "draftline" / "pwa" / "icons"
BG, PAGE, INK, GREEN, RED = (31, 58, 95), (251, 250, 247), (31, 58, 95), (46, 157, 74), (204, 51, 51)


def png(size: int) -> bytes:
    k = size / 512
    rects = [
        (136, 96, 376, 416, PAGE),
        (176, 148, 336, 164, INK),
        (176, 196, 336, 208, INK),
        (176, 232, 296, 244, INK),
        (176, 284, 336, 296, GREEN),
        (176, 320, 276, 332, RED),
    ]
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            px = BG
            for x0, y0, x1, y1, c in rects:
                if x0 * k <= x < x1 * k and y0 * k <= y < y1 * k:
                    px = c
            row.extend(px)
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(tag: bytes, data: bytes) -> bytes:
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for s in (192, 512):
        (OUT / f"icon-{s}.png").write_bytes(png(s))
        print("wrote", OUT / f"icon-{s}.png")
