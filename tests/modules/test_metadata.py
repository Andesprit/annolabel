"""Dataset copies must not say where a photo was taken."""

import io

import pytest
from PIL import Image, PngImagePlugin

from annolabel.modules.metadata import without_metadata


def _photo(kind: str, **options: object) -> bytes:
    image = Image.effect_noise((64, 48), 60).convert("RGB")
    exif = Image.Exif()
    exif[0x010F] = "SecretPhone"
    exif.get_ifd(0x8825)[2] = (4.0, 35.0, 53.0)
    buffer = io.BytesIO()
    image.save(buffer, kind, exif=exif, **options)
    return buffer.getvalue()


def _same_pixels(a: bytes, b: bytes) -> bool:
    with Image.open(io.BytesIO(a)) as x, Image.open(io.BytesIO(b)) as y:
        return x.tobytes() == y.tobytes()


@pytest.mark.parametrize("progressive", [False, True])
def test_jpeg_loses_everything_private_and_no_pixel(progressive: bool) -> None:
    data = (
        _photo("JPEG", progressive=progressive, comment=b"SecretNote", icc_profile=b"color" * 9)
        + b"SecretVideo"
    )
    clean = without_metadata(data, "JPEG")
    assert b"Secret" in data and b"Secret" not in clean and _same_pixels(data, clean)
    with Image.open(io.BytesIO(clean)) as image:
        assert not image.getexif() and image.info["icc_profile"] == b"color" * 9


def test_png_loses_everything_private_and_no_pixel() -> None:
    note = PngImagePlugin.PngInfo()
    note.add_text("Comment", "SecretNote")
    data = _photo("PNG", pnginfo=note)
    clean = without_metadata(data, "PNG")
    assert b"Secret" in data and b"Secret" not in clean and _same_pixels(data, clean)


def test_webp_with_private_data_and_cut_files_are_encoded_again() -> None:
    assert without_metadata(_photo("WEBP"), "WEBP") is None
    assert without_metadata(_photo("JPEG")[:-9], "JPEG") is None
    assert without_metadata(_photo("PNG")[:-9], "PNG") is None
