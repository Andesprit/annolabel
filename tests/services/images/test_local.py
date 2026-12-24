"""Exercise the image service against actual files and EXIF metadata."""

import hashlib
from pathlib import Path

import pytest
from PIL import Image, ImageOps

from annolabel.services.images.base import UnreadableImage
from annolabel.services.images.local import LocalImageService


def test_orients_pixels_without_modifying_source(tmp_path: Path) -> None:
    path = tmp_path / "rotated.jpg"
    image = Image.new("RGB", (80, 40), "red")
    image.paste("blue", (0, 0, 40, 20))
    exif = Image.Exif()
    exif[274] = 6
    image.save(path, exif=exif)
    original = path.read_bytes()
    actual, info = LocalImageService().load(path)
    with Image.open(path) as raw:
        assert actual.tobytes() == ImageOps.exif_transpose(raw).convert("RGB").tobytes()
    assert actual.size == (40, 80) == (info.width, info.height)
    assert info.sha256 == hashlib.sha256(original).hexdigest()
    assert path.read_bytes() == original


def test_rejects_multiframe_images(tmp_path: Path) -> None:
    path = tmp_path / "animated.gif"
    Image.new("RGB", (10, 10), "red").save(
        path, save_all=True, append_images=[Image.new("RGB", (10, 10), "blue")]
    )
    with pytest.raises(ValueError, match="multi-frame"):
        LocalImageService().load(path)


def test_phone_photo_with_a_second_frame_opens_and_animations_do_not(tmp_path: Path) -> None:
    first, second = Image.new("RGB", (40, 30), "red"), Image.new("RGB", (40, 30), "blue")
    phone = tmp_path / "phone.jpg"
    first.save(phone, "MPO", save_all=True, append_images=[second])
    image, info = LocalImageService().load(phone)
    assert image.getpixel((5, 5))[0] > 200 and LocalImageService().identify(phone) == info
    moving = tmp_path / "moving.gif"
    first.save(moving, save_all=True, append_images=[second])
    with pytest.raises(ValueError, match="multi-frame"):
        LocalImageService().load(moving)


def test_sixteen_bit_gray_stays_visible(tmp_path: Path) -> None:
    path = tmp_path / "scan.png"
    Image.new("I;16", (4, 4), 32768).save(path)
    image, _ = LocalImageService().load(path)
    assert image.mode == "RGB" and image.getpixel((0, 0)) == (128, 128, 128)


@pytest.mark.parametrize(("mode", "full"), [("I;16", 65535), ("I;16", 4095), ("F", 1.0)])
def test_deep_gray_uses_the_whole_visible_range(tmp_path: Path, mode: str, full: float) -> None:
    path = tmp_path / "scan.tif"
    image = Image.new(mode, (3, 1))
    for x, share in enumerate((0, 0.5, 1)):
        image.putpixel((x, 0), full * share if mode == "F" else int(full * share))
    image.save(path)
    shown, _ = LocalImageService().load(path)
    values = [shown.getpixel((x, 0))[0] for x in range(3)]
    assert values[0] == 0 and 126 <= values[1] <= 128 and values[2] >= 254


@pytest.mark.parametrize("suffix", ["jpg", "png", "webp", "tif"])
@pytest.mark.parametrize("orientation", range(1, 9))
def test_identify_agrees_with_decoded_pixels(tmp_path: Path, orientation: int, suffix: str) -> None:
    exif = Image.Exif()
    exif[274] = orientation
    path = tmp_path / f"x.{suffix}"
    Image.new("RGB", (40, 30)).save(path, exif=exif)
    info = LocalImageService().identify(path)
    assert info == LocalImageService().load(path)[1]
    assert (info.width, info.height) == ((40, 30) if orientation < 5 else (30, 40))


def test_unreadable_files_are_explained(tmp_path: Path) -> None:
    path = tmp_path / "photo.heic"
    path.write_bytes(b"not an image")
    with pytest.raises(UnreadableImage, match="known format") as error:
        LocalImageService().identify(path)
    assert "JPEG or PNG" in error.value.recovery
