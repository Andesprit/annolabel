"""Take private data out of a picture file without touching its pixels.

A phone writes the place, the time and the owner's device into every photo. A dataset is made to
be shared, so copies in a dataset keep only what is needed to show the picture.
"""

import re
import struct

# The next marker inside picture data; FF00 and restart markers belong to the data.
_MARKER = re.compile(rb"\xff+([^\x00\xd0-\xd7\xff])")
_PNG_KEEP = {
    *(b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS"),
    *(b"gAMA", b"cHRM", b"sRGB", b"iCCP", b"sBIT", b"cICP", b"pHYs"),
}


def _jpeg(data: bytes) -> bytes | None:
    parts, at = [data[:2]], 2
    while found := _MARKER.search(data, at):
        marker, start = found.group(1)[0], found.end() - 2
        if start > at:
            parts.append(data[at:start])
        if marker == 0xD9:
            # Phones hide a video or a second photo after the end.
            return b"".join([*parts, b"\xff\xd9"])
        end = start + 2 + int.from_bytes(data[start + 2 : start + 4])
        segment = data[start:end]
        color = marker == 0xE2 and segment[4:16] == b"ICC_PROFILE\x00"
        private = (0xE1 <= marker <= 0xEF and marker != 0xEE and not color) or marker == 0xFE
        if not private:
            parts.append(segment)
        at = end
    return None


def _png(data: bytes) -> bytes | None:
    parts, at = [data[:8]], 8
    while at + 12 <= len(data):
        size, name = struct.unpack(">I4s", data[at : at + 8])
        end = at + 12 + size
        if name in _PNG_KEEP:
            parts.append(data[at:end])
        if name == b"IEND":
            return b"".join(parts)
        at = end
    return None


def without_metadata(data: bytes, kind: str) -> bytes | None:
    """Return the same picture without place, time, device, comments or hidden extras.

    :param data: Picture file.
    :param kind: Pillow format name.
    :returns: File bytes, or None when the picture has to be encoded again to be clean.
    """
    if kind == "JPEG":
        return _jpeg(data)
    if kind == "PNG":
        return _png(data)
    if kind == "WEBP":
        return None if b"EXIF" in data or b"XMP " in data else data
    return data
