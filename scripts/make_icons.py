"""Draw the app icons with the standard library only (no Pillow needed).

Run it from the repository root: python scripts/make_icons.py
It writes app/static/icons/icon-192.png and icon-512.png. The picture is a white ring and dot
(a signal) on the header's dark blue. The icons are already committed, so you only run this
to change the look.
"""

import struct
import zlib
from pathlib import Path

BLUE = (0x1B, 0x3A, 0x57)
WHITE = (255, 255, 255)
OUT = Path(__file__).resolve().parent.parent / "app" / "static" / "icons"


def pixel(x: float, y: float) -> tuple[int, int, int]:
    """Colour at a point where 0..1 is the whole icon. Ring plus dot, safe for round masks."""
    distance = ((x - 0.5) ** 2 + (y - 0.5) ** 2) ** 0.5
    if distance < 0.09 or 0.22 < distance < 0.29:
        return WHITE
    return BLUE


def png(size: int) -> bytes:
    rows = bytearray()
    for row in range(size):
        rows.append(0)  # filter type: none
        for col in range(size):
            rows.extend(pixel((col + 0.5) / size, (row + 0.5) / size))

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)  # 8-bit RGB
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(bytes(rows), 9))
        + chunk(b"IEND", b"")
    )


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for size in (192, 512):
        (OUT / f"icon-{size}.png").write_bytes(png(size))
        print("wrote", OUT / f"icon-{size}.png")
