"""Local image loading through Pillow."""

import hashlib
import io
import warnings
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from annolabel.schemas.annotations import ImageInfo
from annolabel.services.images.base import ImageServiceBase, UnreadableImage

ORIENTATION = 0x0112
# Pillow warns from 89 megapixels. These are the user's own files, and large scans are normal;
# it still refuses a file that claims to be twice this large.
Image.MAX_IMAGE_PIXELS = 500_000_000
warnings.filterwarnings("ignore", category=Image.DecompressionBombWarning)


def _open(data: bytes, path: Path) -> Image.Image:
    if not data:
        raise UnreadableImage(path, "the file is empty", "Copy the picture again from its source.")
    try:
        source = Image.open(io.BytesIO(data))
    except UnidentifiedImageError:
        raise UnreadableImage(
            path,
            "it is damaged, or it is not a picture in a known format",
            "Open it in a picture viewer. If it opens there, save it as JPEG or PNG and use that.",
        ) from None
    except Image.DecompressionBombError:
        raise UnreadableImage(
            path, "it has more than 1,000 megapixels", "Cut it into smaller pictures first."
        ) from None
    # Phones store a depth map or a second exposure after the photo; the photo is frame one.
    if source.format != "MPO" and getattr(source, "n_frames", 1) != 1:
        raise UnreadableImage(
            path,
            "multi-frame images are unsupported",
            "Save one frame of the animation as PNG and use that.",
        )
    return source


def _visible_gray(image: Image.Image) -> Image.Image:
    """Fit deep gray into eight bits; Pillow would cut it off to white or black."""
    image = image.convert("F")
    low, high = image.getextrema()
    if low < 0 or high > 65535:
        start, full = low, high - low
    else:
        # Scanners store 12 bits in a 16-bit file. Fixed steps keep a set of scans comparable.
        start, full = 0, next(top for top in (1, 255, 4095, 65535) if high <= top)
    factor = 256 / (full + 1) if full > 1 else 255 / (full or 1)
    return image.point(lambda value: value * factor - start * factor).convert("L")


class LocalImageService(ImageServiceBase):
    """Read single-frame raster files from the local filesystem."""

    def load(self, path: Path) -> tuple[Image.Image, ImageInfo]:
        """Read pixels, apply EXIF orientation, and identify the source bytes.

        :param path: Source image file.
        :returns: Oriented RGB pixels and source identity.
        """
        data = path.read_bytes()
        with _open(data, path) as source:
            try:
                source.load()
            except (OSError, SyntaxError, ValueError):
                raise UnreadableImage(
                    path,
                    "the file is damaged or cut off",
                    "Copy the picture again from its source.",
                ) from None
            # In place and without a needless convert: a copy of a huge picture costs 400 MB.
            ImageOps.exif_transpose(source, in_place=True)
            image = source
            if image.mode.startswith("I") or image.mode == "F":
                image = _visible_gray(image)
            if image.mode not in {"RGB", "RGBA", "RGBX", "P"}:
                # A gray or CMYK color profile does not describe the RGB result.
                image.info.pop("icc_profile", None)
            if image.mode != "RGB":
                image = image.convert("RGB")
        return image, self._info(path, data, image.size)

    def identify(self, path: Path) -> ImageInfo:
        """Read the header and hash the file without decoding pixels.

        :param path: Source image file.
        :returns: Source identity with oriented dimensions.
        """
        data = path.read_bytes()
        with _open(data, path) as source:
            size = source.size
            # Pillow reports a TIFF already turned, and every other format as stored.
            if source.format != "TIFF" and source.getexif().get(ORIENTATION) in {5, 6, 7, 8}:
                size = size[::-1]
        return self._info(path, data, size)

    @staticmethod
    def _info(path: Path, data: bytes, size: tuple[int, int]) -> ImageInfo:
        return ImageInfo(
            file=path.name,
            width=size[0],
            height=size[1],
            sha256=hashlib.sha256(data).hexdigest(),
        )
