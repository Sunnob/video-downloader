"""Generate LinkDrop's simple original icon using only Python's standard library."""
import struct
import zlib
from pathlib import Path


def png(size):
    rows = bytearray()
    for y in range(size):
        rows.append(0)
        for x in range(size):
            u, v = x / size * 64, y / size * 64
            corner = min(u, 64 - u) < 8 and min(v, 64 - v) < 8
            arrow = (29 <= u <= 35 and 13 <= v <= 37) or (28 <= v <= 44 and abs(u - 32) <= 44 - v and abs(u - 32) >= 37 - v) or (17 <= u <= 47 and 48 <= v <= 52)
            color = (124, 228, 188, 255) if arrow else (17, 24, 39, 0 if corner else 255)
            rows.extend(color)
    def chunk(name, data):
        return struct.pack('>I', len(data)) + name + data + struct.pack('>I', zlib.crc32(name + data))
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', size, size, 8, 6, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(bytes(rows))) + chunk(b'IEND', b'')


if __name__ == '__main__':
    images = [(n, png(n)) for n in (64, 128, 256)]
    header = struct.pack('<HHH', 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = bytearray()
    for size, data in images:
        entries += struct.pack('<BBBBHHII', size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    destination = Path(__file__).resolve().parents[1] / 'assets' / 'linkdrop.ico'
    destination.parent.mkdir(exist_ok=True)
    destination.write_bytes(header + entries + b''.join(data for _, data in images))
