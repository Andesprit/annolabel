import io
import random
import struct
import zlib

import pytest
from PIL import Image, ImageCms

from annolabel.modules import png


@pytest.mark.parametrize("mode", ["RGB", "L"])
@pytest.mark.parametrize("size", [(1, 1), (1, 9), (9, 1), (37, 23), (64, 65)])
def test_png_is_lossless_in_one_and_many_strips(monkeypatch, mode, size):
    pixels = random.Random(1).randbytes(size[0] * size[1] * len(mode))
    source = Image.frombytes(mode, size, pixels)
    for strip in (1 << 21, 700, 1):
        monkeypatch.setattr(png, "STRIP", strip)
        data = png.encode(source)
        Image.open(io.BytesIO(data)).verify()  # chunk checksums
        with Image.open(io.BytesIO(data)) as saved:
            assert (saved.format, saved.mode, saved.size) == ("PNG", mode, size)
            assert saved.tobytes() == pixels


def test_png_stream_has_a_valid_checksum(monkeypatch):
    """zlib checks the Adler-32 sum; Pillow does not."""
    monkeypatch.setattr(png, "STRIP", 5000)
    source = Image.effect_noise((300, 200), 80)
    data = png.encode(source)
    start = data.index(b"IDAT")
    (length,) = struct.unpack(">I", data[start - 4 : start])
    raw = zlib.decompress(data[start + 4 : start + 4 + length])
    assert len(raw) == 200 * 301


def test_png_keeps_the_color_profile_and_other_modes():
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    image = Image.new("RGB", (5, 5), "red")
    image.info["icc_profile"] = profile
    assert Image.open(io.BytesIO(png.encode(image))).info["icc_profile"] == profile
    for mode in ("P", "I;16", "1", "RGBA"):
        assert Image.open(io.BytesIO(png.encode(Image.new(mode, (3, 3))))).mode == mode
