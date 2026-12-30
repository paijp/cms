"""Format, width and height of a JPEG, PNG, GIF or WebP file, from its header only.

Standard library only, and nothing is decoded: an image library that is not
updated automatically would be exposed to whatever is uploaded.
"""
import struct

HEAD = 4 * 1024 * 1024      # a JPEG may have large metadata in front of its size
MAX_PIXELS = 178956970      # more is refused: it would need too much memory to show or print


def _jpeg(b):
    p = 2
    while p + 4 <= len(b):
        if b[p] != 0xFF:
            return None
        m = b[p + 1]
        if m == 0xFF:                               # fill byte
            p += 1
            continue
        if m == 0x01 or 0xD0 <= m <= 0xD7:          # markers without a length
            p += 2
            continue
        if m in (0xD8, 0xD9, 0xDA):                 # image data before any size
            return None
        n = struct.unpack_from('>H', b, p + 2)[0]
        if n < 2:
            return None
        if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
            if n < 8 or p + 9 > len(b):
                return None
            h, w = struct.unpack_from('>HH', b, p + 5)
            return w, h
        p += 2 + n
    return None


def _webp(b):
    kind = b[12:16]
    if kind == b'VP8 ' and b[23:26] == b'\x9d\x01\x2a':
        w, h = struct.unpack_from('<HH', b, 26)
        return w & 0x3FFF, h & 0x3FFF
    if kind == b'VP8L' and b[20:21] == b'\x2f':
        v = struct.unpack_from('<I', b, 21)[0]
        return (v & 0x3FFF) + 1, (v >> 14 & 0x3FFF) + 1
    if kind == b'VP8X' and len(b) >= 30:
        return int.from_bytes(b[24:27], 'little') + 1, int.from_bytes(b[27:30], 'little') + 1
    return None


def image_size(b):
    """(format, width, height) with format JPEG, PNG, GIF or WEBP; None for anything else,
    also if the header is cut short. The image data itself is not checked."""
    fmt = size = None
    try:
        if b[:3] == b'\xff\xd8\xff':
            fmt, size = 'JPEG', _jpeg(b)
        elif b[:8] == b'\x89PNG\r\n\x1a\n' and b[12:16] == b'IHDR':
            fmt, size = 'PNG', struct.unpack_from('>II', b, 16)
        elif b[:6] in (b'GIF87a', b'GIF89a'):
            fmt, size = 'GIF', struct.unpack_from('<HH', b, 6)
        elif b[:4] == b'RIFF' and b[8:12] == b'WEBP':
            fmt, size = 'WEBP', _webp(b)
    except struct.error:                            # cut short
        return None
    return (fmt,) + tuple(size) if size and 0 < size[0] * size[1] <= MAX_PIXELS else None


def file_image_size(path):
    try:
        with open(path, 'rb') as f:
            return image_size(f.read(HEAD))
    except OSError:
        return None
