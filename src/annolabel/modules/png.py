"""Write PNG files quickly: strips of a picture are compressed side by side.

Pillow encodes a PNG on one core and tries five filters for every row. Pictures here use one
filter, the difference with the row above, which gives files of about the same size.
"""

import io
import struct
import zlib
from pathlib import Path

from PIL import Image, ImageChops

from annolabel.modules.parallel import parallel

# Bytes of pixels per strip; small pictures are one strip.
STRIP = 1 << 21
CHANNELS = {"L": (0, 1), "RGB": (2, 3)}


def _chunk(name: bytes, *data: bytes) -> list[bytes]:
    checksum = zlib.crc32(name)
    for piece in data:
        checksum = zlib.crc32(piece, checksum)
    size = struct.pack(">I", sum(map(len, data)))
    return [size, name, *data, struct.pack(">I", checksum)]


def _joined(first: int, second: int, length: int) -> int:
    """Combine the Adler-32 sums of two neighbors; length is that of the second."""
    low = (first & 0xFFFF) + (second & 0xFFFF) - 1
    high = (first >> 16) + (second >> 16) + length * ((first & 0xFFFF) - 1)
    return (high % 65521) << 16 | low % 65521


def _pieces(image: Image.Image) -> list[bytes]:
    """Encode without joining: for a huge picture every copy costs hundreds of megabytes."""
    if image.mode not in CHANNELS or "transparency" in image.info:
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        return [buffer.getvalue()]
    color, channels = CHANNELS[image.mode]
    width, height = image.size
    stride = width * channels
    rows = max(1, STRIP // stride)

    def strip(top: int) -> tuple[bytes, int, int]:
        bottom = min(height, top + rows)
        # Outside the picture a crop is black, which is what PNG expects above the first row.
        above = image.crop((0, top - 1, width, bottom - 1))
        pixels = memoryview(
            ImageChops.subtract_modulo(image.crop((0, top, width, bottom)), above).tobytes()
        )
        data = b"".join(
            part
            for start in range(0, len(pixels), stride)
            for part in (b"\2", pixels[start : start + stride])
        )
        packer = zlib.compressobj(1, zlib.DEFLATED, -15, 9)
        last = bottom == height
        packed = packer.compress(data) + packer.flush(zlib.Z_FINISH if last else zlib.Z_FULL_FLUSH)
        return packed, zlib.adler32(data), len(data)

    image.load()
    strips = parallel(strip, range(0, height, rows))
    checksum = 1
    for _, part, length in strips:
        checksum = _joined(checksum, part, length)
    profile = image.info.get("icc_profile")
    return [
        b"\x89PNG\r\n\x1a\n",
        *_chunk(b"IHDR", struct.pack(">2I5B", width, height, 8, color, 0, 0, 0)),
        *(_chunk(b"iCCP", b"ICC Profile\0\0", zlib.compress(profile)) if profile else []),
        *_chunk(b"IDAT", b"\x78\x01", *(s[0] for s in strips), checksum.to_bytes(4)),
        *_chunk(b"IEND"),
    ]


def encode(image: Image.Image) -> bytes:
    """Encode a picture as PNG without loss.

    :param image: Any picture; modes other than RGB and L are left to Pillow.
    :returns: File contents.
    """
    return b"".join(_pieces(image))


def save(image: Image.Image, path: Path) -> None:
    """Write a picture as a PNG file."""
    with path.open("wb") as handle:
        handle.writelines(_pieces(image))
