from __future__ import annotations

import struct
import zlib
from pathlib import Path

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def decode_png(data: bytes) -> tuple[int, int, list[tuple[int, int, int]]]:
    if not data.startswith(PNG_SIGNATURE):
        raise ValueError("not a PNG image")
    pos, width, height, color, depth, interlace = 8, 0, 0, 0, 0, 0
    compressed = bytearray()
    while pos + 12 <= len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        kind = data[pos + 4:pos + 8]
        end = pos + 12 + length
        if end > len(data):
            raise ValueError("truncated PNG")
        chunk = data[pos + 8:pos + 8 + length]
        if kind == b"IHDR":
            width, height, depth, color, _, _, interlace = struct.unpack(">IIBBBBB", chunk)
        elif kind == b"IDAT":
            compressed.extend(chunk)
        elif kind == b"IEND":
            break
        pos = end
    if width < 1 or height < 1 or depth != 8 or color not in (2, 6) or interlace != 0:
        raise ValueError("PNG must be non-interlaced 8-bit RGB or RGBA")
    channels = 3 if color == 2 else 4
    stride = width * channels
    raw = zlib.decompress(bytes(compressed))
    if len(raw) != height * (stride + 1):
        raise ValueError("invalid PNG data size")
    pixels, previous, offset = [], bytearray(stride), 0
    for _ in range(height):
        filt = raw[offset]
        scan = bytearray(raw[offset + 1:offset + 1 + stride])
        offset += stride + 1
        for i in range(stride):
            left = scan[i - channels] if i >= channels else 0
            above = previous[i]
            upper_left = previous[i - channels] if i >= channels else 0
            if filt == 1:
                scan[i] = (scan[i] + left) & 255
            elif filt == 2:
                scan[i] = (scan[i] + above) & 255
            elif filt == 3:
                scan[i] = (scan[i] + (left + above) // 2) & 255
            elif filt == 4:
                p = left + above - upper_left
                distances = (abs(p - left), abs(p - above), abs(p - upper_left))
                predictor = (left, above, upper_left)[distances.index(min(distances))]
                scan[i] = (scan[i] + predictor) & 255
            elif filt != 0:
                raise ValueError("unsupported PNG filter")
        pixels.extend((scan[i], scan[i + 1], scan[i + 2]) for i in range(0, stride, channels))
        previous = scan
    return width, height, pixels


def read_png(path: str | Path) -> tuple[int, int, list[tuple[int, int, int]]]:
    try:
        return decode_png(Path(path).read_bytes())
    except (zlib.error, struct.error, IndexError) as exc:
        raise ValueError("invalid PNG data") from exc


def resize_pixels(width: int, height: int, pixels: list[tuple[int, int, int]], cols: int, rows: int) -> list[tuple[int, int, int]]:
    return [
        pixels[min(height - 1, y * height // max(1, rows)) * width + min(width - 1, x * width // max(1, cols))]
        for y in range(rows) for x in range(cols)
    ]
