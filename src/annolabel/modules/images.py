"""Annotation overlays and masks on in-memory pixels; no inference models."""

from PIL import Image, ImageDraw

from annolabel.modules.masks import fill
from annolabel.modules.plate import (
    INK,
    PAPER,
    draw_figures,
    figures,
    fit,
    font,
    label_colors,
    text_font,
    unit,
)
from annolabel.schemas.annotations import Document


def render(image: Image.Image, document: Document, grid: int = 0) -> Image.Image:
    """Draw numbered objects, whole-image labels, and an optional pixel grid."""
    canvas = image.convert("RGB").copy()
    items = figures(document)
    draw = ImageDraw.Draw(canvas)
    u = unit(canvas.size)
    size = round(13 * u)
    if grid:
        for x in range(0, image.width, grid):
            draw.line([(x, 0), (x, image.height)], fill=INK, width=3)
            draw.line([(x, 0), (x, image.height)], fill=PAPER)
        for y in range(0, image.height, grid):
            draw.line([(0, y), (image.width, y)], fill=INK, width=3)
            draw.line([(0, y), (image.width, y)], fill=PAPER)
    colors = label_colors([item.label for item in items])
    for item in items:
        if item.polygon:
            # A light fill shows which side of the outline is the object.
            x1, y1 = (int(v) for v in item.box[:2])
            area = (x1, y1, min(image.width, int(item.box[2]) + 1), int(item.box[3]) + 1)
            mask = Image.new("L", (area[2] - x1, area[3] - y1), 0)
            ImageDraw.Draw(mask).polygon([(x - x1, y - y1) for x, y in item.polygon], fill=56)
            canvas.paste(colors[item.label], (x1, y1), mask)
    draw_figures(canvas, items, colors)
    if grid:
        style = {"font": font(size), "fill": INK, "stroke_width": 2, "stroke_fill": PAPER}
        for x in range(0, image.width, grid):
            draw.text((x + 3, 1), str(x), **style)
        for y in range(grid, image.height, grid):
            draw.text((3, y + 1), str(y), **style)
    y = round((26 if grid else 6) * u)
    for annotation in document.annotations:
        name = fit(annotation.label, round(16 * u), image.width * 0.6)
        if annotation.kind == "label" and name:
            x, face = round(6 * u), text_font(name, round(16 * u))
            box = draw.textbbox((x + 6 * u, y + 4 * u), name, font=face)
            draw.rectangle((x, y, box[2] + 6 * u, box[3] + 5 * u), fill=INK, outline=PAPER)
            draw.text((x + 6 * u, y + 4 * u), name, font=face, fill=PAPER)
            y = round(box[3] + 9 * u)
    return canvas


def polygon_mask(document: Document, annotation_id: str) -> Image.Image:
    """Rasterize one polygon to an 8-bit binary mask (0/255)."""
    annotation = next((a for a in document.annotations if a.id == annotation_id), None)
    if annotation is None or annotation.kind != "polygon":
        raise ValueError("mask requires the ID of an existing polygon")
    mask = Image.new("L", (document.image.width, document.image.height), 0)
    fill(ImageDraw.Draw(mask), annotation.points, 255)
    return mask
