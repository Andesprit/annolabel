"""Pixel masks: one picture of classes and one picture of objects per image."""

import math
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from PIL import Image, ImageColor, ImageDraw

from annolabel.modules.parallel import parallel
from annolabel.modules.plate import COLORS
from annolabel.schemas.annotations import Point

if TYPE_CHECKING:
    from annolabel.modules.dataset import Record

README = (
    "Masks have the same name and size as their image. 0 is background.\n"
    "masks/classes: the pixel value is the class, counted from 1 in categories.json order.\n"
    "masks/objects: 16-bit; the pixel value is the object's number in the annotation file.\n"
    "Where objects overlap, the smaller one is on top.\n"
)


def fill(brush: ImageDraw.ImageDraw, points: Sequence[Point], value: int) -> None:
    """Paint every pixel whose center is inside the outline, the rule COCO tools use.

    Pillow's own polygon also paints the pixels that touch the right and the bottom edge.
    """
    rows: dict[int, list[float]] = {}
    for (ax, ay), (bx, by) in zip(points, [*points[1:], points[0]]):
        if ay > by:
            ax, ay, bx, by = bx, by, ax, ay
        for y in range(math.ceil(ay - 0.5), math.ceil(by - 0.5)):
            rows.setdefault(y, []).append(ax + (y + 0.5 - ay) * (bx - ax) / (by - ay))
    painted = False
    for y, crossings in rows.items():
        crossings.sort()
        for left, right in zip(crossings[::2], crossings[1::2]):
            first, last = math.ceil(left - 0.5), math.ceil(right - 0.5) - 1
            if first <= last:
                brush.line((first, y, last, y), fill=value)
                painted = True
    if not painted:
        # Thinner than a pixel: a mark that is too wide is better than a lost object.
        brush.polygon(points, fill=value)


def write(root: Path, records: list["Record"], category_ids: dict[str, int]) -> str:
    """Rasterize every object into indexed PNGs."""
    if len(category_ids) > 255:
        raise ValueError("masks support at most 255 labels")
    palette = [0, 0, 0]
    for index in range(255):
        palette.extend(ImageColor.getrgb(COLORS[index % len(COLORS)]))
    for split in {r.split for r in records}:
        for name in ("classes", "objects"):
            (root / "masks" / name / split).mkdir(parents=True)

    def draw(record: "Record") -> None:
        size = (record.document.image.width, record.document.image.height)
        classes, objects = Image.new("P", size, 0), Image.new("I", size, 0)
        classes.putpalette(palette)
        brushes = [
            (ImageDraw.Draw(classes), lambda f: category_ids[f.label]),
            (ImageDraw.Draw(objects), lambda f: f.number),
        ]

        def area(figure: object) -> float:
            x1, y1, x2, y2 = figure.box
            return (x2 - x1) * (y2 - y1)

        for figure in sorted(record.figures, key=area, reverse=True):
            x1, y1, x2, y2 = figure.box
            for brush, value in brushes:
                points = figure.polygon or ((x1, y1), (x2, y1), (x2, y2), (x1, y2))
                fill(brush, points, value(figure))
        classes.save(root / "masks/classes" / record.split / f"{record.stem}.png")
        objects.convert("I;16").save(root / "masks/objects" / record.split / f"{record.stem}.png")

    parallel(draw, records)
    return "masks"
