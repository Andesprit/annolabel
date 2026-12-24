"""Build one self-contained review page: pictures, labels, findings, style and script."""

import base64
import io
import json

from PIL import Image

from annolabel.modules.plate import ASSETS, COLORS


def picture(image: Image.Image, longest: int, quality: int = 82) -> bytes:
    """Encode a smaller copy as base64 JPEG."""
    copy = image
    if max(image.size) > longest:
        copy = image.copy()
        copy.thumbnail((longest, longest), Image.Resampling.LANCZOS, reducing_gap=2.0)
    buffer = io.BytesIO()
    copy.save(
        buffer, "JPEG", quality=quality, optimize=False, icc_profile=image.info.get("icc_profile")
    )
    return base64.b64encode(buffer.getvalue())


def picture_size(count: int) -> int:
    """Choose the picture size so that large folders still make a page that opens."""
    sizes = [(60, 1600), (250, 1100), (1000, 800)]
    return next((size for most, size in sizes if count <= most), 560)


def _safe(data: object) -> str:
    # A label may contain "</script>"; escaped it cannot end the script element.
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return text.replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def build(
    images: list[dict], pictures: list[bytes], source: str, title: str, sample: dict
) -> list[bytes]:
    """Fill the page template.

    :param images: Per-image data for the script.
    :param pictures: Base64 JPEGs in the same order.
    :param source: Path shown in the commands of the page.
    :param title: Name of the set.
    :param sample: Random looks from earlier pages.
    :returns: Pieces of the HTML document in order; joined they would need twice the memory.
    """
    faces = "".join(
        f"@font-face{{font-family:Sofia;font-weight:{weight};font-stretch:{stretch};"
        "src:url(data:font/woff2;base64,"
        f"{base64.b64encode((ASSETS / f'{name}.woff2').read_bytes()).decode()}) format('woff2')}}"
        for name, weight, stretch in [
            ("text", 400, "100%"),
            ("title", 800, "100%"),
            ("tag", 650, "87.5%"),
        ]
    )
    data = {
        "title": title,
        "source": source,
        "colors": COLORS,
        "sample": {key: sample[key] for key in ("looked", "wrong")},
        "images": images,
    }
    parts = {
        "/*FONTS*/": faces,
        "/*DATA*/null": _safe(data),
        "<!--TITLE-->": title.replace("&", "&amp;").replace("<", "&lt;"),
    }
    html = (ASSETS / "page.html").read_bytes().decode()
    # Fill the title and data last, so their text is never searched for another marker.
    before, after = html.split("<!--PICTURES-->")
    for marker, value in parts.items():
        before, after = before.replace(marker, value, 1), after.replace(marker, value, 1)
    blocks = [
        piece
        for i, data in enumerate(pictures)
        for piece in (b'<script type="text/plain" id="picture-%d">' % i, data, b"</script>\n")
    ]
    return [before.encode(), *blocks, after.encode()]
