"""One drawing style for every AnnoLabel picture: numbered figures with a key.

Color means label, the number means object. Every line is a light color inside a dark edge,
so it stays visible on dark, bright and busy photos, and for color-blind readers.
"""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from annolabel.schemas.annotations import Document

ASSETS = Path(__file__).parent.parent / "assets"
INK, PAPER, MUTED, RULE = "#15181c", "#ffffff", "#5b626b", "#d9dce0"
# The outline's dark edge. With the colors below, one of the two lines has at least 3:1
# contrast on every background, mid-gray included.
EDGE = "#050608"
# Hues after Okabe and Ito, tuned to stay apart for color-blind people too.
COLORS = (
    "#7cd0ff",
    "#f0a500",
    "#34c997",
    "#f0e442",
    "#ff935a",
    "#e09fc8",
    "#9fa8ff",
    "#e4e7ec",
)
# Used only for names our own font cannot draw, such as Chinese or Arabic.
SYSTEM_FONTS = (
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/segoeui.ttf",
)


@dataclass(frozen=True)
class Figure:
    """One object as drawn: its number is its position in the annotation file."""

    number: int
    key: str
    label: str
    box: tuple[float, float, float, float]
    polygon: tuple[tuple[float, float], ...] | None
    note: str | None = None
    line: tuple[tuple[float, float], ...] | None = None
    # A line without a box or an outline has no area; its box can be flat.
    open: bool = False


def figures(document: Document) -> list[Figure]:
    """Number the objects of a document in saved order."""
    grouped: dict[str, list] = {}
    for a in document.annotations:
        if a.kind != "label":
            grouped.setdefault(a.object_id, []).append(a)
    result = []
    for number, (key, members) in enumerate(grouped.items(), 1):
        polygon = next((a.points for a in members if a.kind == "polygon"), None)
        line = next((a.points for a in members if a.kind == "line"), None)
        closed = next((a.points for a in members if a.kind == "box"), polygon)
        points = closed or line
        xs, ys = zip(*points)
        result.append(
            Figure(
                number,
                key,
                members[0].label,
                (min(xs), min(ys), max(xs), max(ys)),
                tuple(polygon) if polygon else None,
                next((a.note for a in members if a.note), None),
                tuple(line) if line else None,
                closed is None,
            )
        )
    return result


def label_colors(labels: list[str]) -> dict[str, str]:
    """Give every label one color, in order of first appearance."""
    return {name: COLORS[i % len(COLORS)] for i, name in enumerate(dict.fromkeys(labels))}


# Pictures on one contact sheet.
SHEET = 12


@lru_cache(maxsize=64)
def font(size: int, name: str = "tag") -> ImageFont.FreeTypeFont:
    """Load one of the three packaged faces: tag, text or title."""
    return ImageFont.truetype(str(ASSETS / f"{name}.ttf"), size)


@lru_cache(maxsize=1)
def _glyphs() -> frozenset[int]:
    # The packaged subset; see the ranges in docs/architecture.md.
    ranges = [(0x20, 0x250), (0x370, 0x530), (0x1E00, 0x1F00), (0x2010, 0x2030)]
    return frozenset(c for a, b in ranges for c in range(a, b)) | {0x20AC, 0x2122, 0x2212}


@lru_cache(maxsize=512)
def text_font(text: str, size: int, name: str = "tag") -> ImageFont.FreeTypeFont | None:
    """Pick a face that can draw this text, or None when this computer has no such font."""
    if all(ord(c) in _glyphs() for c in text):
        return font(size, name)
    for path in SYSTEM_FONTS:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return None


@lru_cache(maxsize=4096)
def _glyph(char: str, face: ImageFont.FreeTypeFont) -> tuple[Image.Image | None, int, int, float]:
    """Render one character once: its picture, its place next to the baseline and its width."""
    x1, y1, x2, y2 = (round(v) for v in face.getbbox(char, anchor="ls"))
    if x1 >= x2 or y1 >= y2:
        return None, 0, 0, face.getlength(char)
    tile = Image.new("L", (x2 - x1, y2 - y1))
    ImageDraw.Draw(tile).text((-x1, -y1), char, fill=255, font=face, anchor="ls")
    return tile, x1, y1, face.getlength(char)


def write(
    draw: ImageDraw.ImageDraw,
    xy: tuple[float, float],
    text: str,
    face: ImageFont.FreeTypeFont,
    fill: str,
    anchor: str = "la",
) -> None:
    """Draw text like Pillow does, but shape every character only once.

    A dense picture has thousands of short texts, and shaping took most of the drawing time.
    """
    if not str(face.path).startswith(str(ASSETS)):
        # Scripts such as Arabic need real shaping.
        draw.text(xy, text, font=face, fill=fill, anchor=anchor)
        return
    glyphs = [_glyph(char, face) for char in text]
    ascent, descent = face.getmetrics()
    x = xy[0] - {"l": 0, "m": 0.5, "r": 1}[anchor[0]] * sum(g[3] for g in glyphs)
    y = round(xy[1] + {"a": ascent, "m": (ascent - descent) / 2, "s": 0}[anchor[1]])
    for tile, left, top, width in glyphs:
        if tile:
            draw.bitmap((round(x) + left, y + top), tile, fill=fill)
        x += width


def fit(text: str, size: int, width: float, name: str = "tag") -> str:
    """Shorten text with an ellipsis so it fits a width."""
    face = text_font(text, size, name)
    if face is None:
        return ""
    if face.getlength(text) <= width:
        return text
    while text and face.getlength(text + "…") > width:
        text = text[:-1]
    return text.rstrip() + "…" if text else ""


def unit(size: tuple[int, int]) -> float:
    """Scale lines and type with the picture, so they survive a downscaled viewer."""
    return max(1.0, max(size) / 1400)


def _overlap(a: tuple, b: tuple) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def _corners(box: tuple, reach: float) -> list[list[tuple]]:
    x1, y1, x2, y2 = box
    rx, ry = min(reach, (x2 - x1) / 3), min(reach, (y2 - y1) / 3)
    return [
        [(x1, y1 + ry), (x1, y1), (x1 + rx, y1)],
        [(x2 - rx, y1), (x2, y1), (x2, y1 + ry)],
        [(x2, y2 - ry), (x2, y2), (x2 - rx, y2)],
        [(x1 + rx, y2), (x1, y2), (x1, y2 - ry)],
    ]


def draw_figures(
    image: Image.Image,
    items: list[Figure],
    colors: dict[str, str],
    *,
    origin: tuple[float, float] = (0, 0),
    scale: float | tuple[float, float] = 1,
    tags: bool = True,
    names: bool = True,
) -> Image.Image:
    """Draw outlines and number tags onto an image, in place.

    :param image: RGB canvas.
    :param items: Figures in source pixels.
    :param colors: Color per label.
    :param origin: Source pixel at the canvas top-left.
    :param scale: Canvas pixels per source pixel, for both axes or as (x, y).
    :param tags: Whether to draw number tags; tiny pictures never get them.
    :param names: Whether tags also carry the label.
    :returns: The same image.
    """
    draw = ImageDraw.Draw(image)
    u = unit(image.size)
    small = min(image.size) < 200
    sx, sy = scale if isinstance(scale, tuple) else (scale, scale)

    def place(point: tuple[float, float]) -> tuple[float, float]:
        x, y = (point[0] - origin[0]) * sx, (point[1] - origin[1]) * sy
        # The last pixel index is one less than the outer edge.
        if image.width - 1 < x <= image.width:
            x = image.width - 1
        if image.height - 1 < y <= image.height:
            y = image.height - 1
        return x, y

    placed = []
    strokes: list[tuple[list[tuple], int, int, str]] = []
    dots: list[tuple[tuple[float, float], int, str]] = []
    for item in items:
        x1, y1 = place(item.box[:2])
        x2, y2 = place(item.box[2:])
        side = max(x2 - x1, y2 - y1) if item.open else min(x2 - x1, y2 - y1)
        line = 1 if small else max(1, round(min(2 * u, max(1, side / 12))))
        edge = 0 if small else max(1, round(line / 2))
        color = colors[item.label]
        placed.append((x1, y1, x2, y2))
        rectangle = [(x1, y1), (x2, y1), (x2, y2), (x1, y2), (x1, y1)]
        if item.polygon:
            points = [place(p) for p in item.polygon]
            strokes.append((points + points[:2], line, edge, color))
            xs, ys = zip(*item.polygon)
            around = (min(xs), min(ys), max(xs), max(ys))
            if any(abs(a - b) > 1 for a, b in zip(around, item.box)):
                # Only a box that says more than the outline earns its own marks.
                thin = max(1, line // 2)
                strokes.extend((c, thin, edge, color) for c in _corners((x1, y1, x2, y2), 14 * u))
        elif not item.open:
            strokes.append((rectangle, line, edge, color))
        if item.line:
            points = [place(p) for p in item.line]
            strokes.append((points, line, edge, color))
            dots.extend((p, line, color) for p in points)
    for points, line, edge, _ in strokes:
        if edge:
            draw.line(points, fill=EDGE, width=line + 2 * edge, joint="curve" if line > 1 else None)
    for points, line, _, color in strokes:
        draw.line(points, fill=color, width=line, joint="curve" if line > 1 else None)
    for (x, y), line, color in dots:
        # White points show where a line was measured.
        r = line + 1
        draw.ellipse((x - r, y - r, x + r, y + r), fill=PAPER, outline=color)
    if tags and not small:
        _draw_tags(draw, image.size, items, placed, colors, u, names)
    return image


def _draw_tags(
    draw: ImageDraw.ImageDraw,
    canvas: tuple[int, int],
    items: list[Figure],
    boxes: list[tuple],
    colors: dict[str, str],
    u: float,
    names: bool,
) -> None:
    """Put each tag beside its figure where it hides the least."""
    crowded = len(items) > 60
    size = round((13 if crowded else 16) * u)
    pad, height, gap = round(5 * u), round(size * 1.4), round(3 * u)
    taken: list[tuple] = []
    # Small figures first: they have the fewest places for a tag.
    order = sorted(range(len(items)), key=lambda i: _overlap(boxes[i], boxes[i]))
    for i in order:
        item, (x1, y1, x2, y2) = items[i], boxes[i]
        number = str(item.number)
        first = round(font(size).getlength(number)) + 2 * pad
        name = fit(item.label, size, 190 * u) if names and not crowded else ""
        second = round(text_font(name, size).getlength(name)) + 2 * pad if name else 0
        reach = first + second + 2 * gap + 2
        # Only these can touch a spot of this figure, also after it is pushed into the picture.
        left, right = min(x1, canvas[0]) - reach, max(x2, 0) + reach
        top, bottom = min(y1, canvas[1]) - 2 * height, max(y2, 0) + 2 * height

        def close(b: tuple) -> bool:
            return b[0] < right and b[2] > left and b[1] < bottom and b[3] > top

        near = [b for j, b in enumerate(boxes) if j != i and close(b)]
        beside = [t for t in taken if close(t)]
        best = None
        for width in dict.fromkeys([first + second, first]):
            spots = [
                (x1, y1 - height - gap),
                (x2 - width, y1 - height - gap),
                (x1, y2 + gap),
                (x2 - width, y2 + gap),
                (x2 + gap, y1),
                (x1 - width - gap, y1),
                (x2 + gap, y2 - height),
                (x1 - width - gap, y2 - height),
                (x1 + gap, y1 + gap),
            ]
            for rank, (x, y) in enumerate(spots):
                x = round(min(max(x, 0), canvas[0] - width - 1))
                y = round(min(max(y, 0), canvas[1] - height - 1))
                spot = (x, y, x + width, y + height)
                cost = (
                    20 * sum(_overlap(spot, t) for t in beside)
                    + sum(_overlap(spot, b) for b in near)
                    + 0.5 * _overlap(spot, (x1, y1, x2, y2))
                    + rank
                    + (0.3 * height * second if width == first and second else 0)
                )
                if best is None or cost < best[0]:
                    best = (cost, spot, width != first)
        _, spot, full = best
        taken.append(spot)
        x, y, right, bottom = spot
        draw.rectangle((x - 1, y - 1, right + 1, bottom + 1), fill=PAPER)
        draw.rectangle((x, y, right, bottom), fill=INK)
        draw.rectangle((x, y, x + first - 1, bottom), fill=colors[item.label])
        middle = y + height / 2
        write(draw, (x + first / 2, middle), number, font(size), INK, "mm")
        if full:
            write(draw, (x + first + pad, middle), name, text_font(name, size), PAPER, "lm")


def spotlight(image: Image.Image, items: list[Figure], scale: float = 1) -> Image.Image:
    """Keep the figures in full color and let the rest of the picture step back."""
    if not items:
        return image
    mask = Image.new("L", image.size, 0)
    draw = ImageDraw.Draw(mask)
    for item in items:
        if item.polygon:
            draw.polygon([(x * scale, y * scale) for x, y in item.polygon], fill=255)
        elif item.open:
            points = [(x * scale, y * scale) for x, y in item.line]
            draw.line(points, fill=255, width=max(8, min(image.size) // 20), joint="curve")
        else:
            draw.rectangle([v * scale for v in item.box], fill=255)
    gray = ImageOps.grayscale(image).convert("RGB")
    calm = Image.blend(Image.blend(image, gray, 0.75), Image.new("RGB", image.size, PAPER), 0.45)
    return Image.composite(image, calm, mask)


def plate(
    image: Image.Image,
    document: Document,
    title: str,
    *,
    colors: dict[str, str] | None = None,
    width: int = 1800,
) -> Image.Image:
    """Set one picture as a printed plate: figures in color, numbers, and a key below.

    :param image: Oriented source pixels.
    :param document: Its annotations.
    :param title: Plate title, normally the filename.
    :param colors: Shared label colors; chosen from this document by default.
    :param width: Width of the finished plate.
    :returns: RGB plate.
    """
    items = figures(document)
    colors = colors or label_colors([i.label for i in items])
    margin = round(width * 0.045)
    inner = width - 2 * margin
    scale = min(inner / image.width, width * 0.95 / image.height)
    size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
    photo = image.resize(size, Image.Resampling.LANCZOS)
    photo = draw_figures(spotlight(photo, items, scale), items, colors, scale=scale, names=False)

    big, body, small = round(width * 0.034), round(width * 0.0145), round(width * 0.012)
    columns = 4 if len(items) > 6 else max(1, min(3, len(items)))
    shown = items[:120]
    rows = -(-len(shown) // columns)
    row_height = round(body * 2.3)
    head = round(margin * 0.9 + big * 1.6)
    key_top = head + size[1] + round(margin * 0.55)
    scenes = [a.label for a in document.annotations if a.kind == "label"]
    foot = round(small * 2.2) if len(items) > len(shown) else 0
    sheet = Image.new("RGB", (width, key_top + rows * row_height + foot + margin), PAPER)
    draw = ImageDraw.Draw(sheet)
    baseline = head - round(big * 0.62)
    counts = f"{len(items)} object" + ("" if len(items) == 1 else "s")
    labels = len({i.label for i in items})
    counts += f", {labels} label" + ("" if labels == 1 else "s")
    if scenes:
        counts = ", ".join(scenes) + "  /  " + counts
    counts = fit(counts, body, inner * 0.45, "text")
    face = text_font(counts, body, "text")
    if counts:
        write(draw, (width - margin, baseline), counts, face, MUTED, "rs")
    title = fit(title, big, inner * 0.5, "title")
    if title:
        write(draw, (margin, baseline), title, text_font(title, big, "title"), INK, "ls")
    left = margin + (inner - size[0]) // 2
    sheet.paste(photo, (left, head))
    gutter = round(body * 1.6)
    step = (inner + gutter) / columns
    for index, item in enumerate(shown):
        # Read down each column, as in a printed key.
        column, row = divmod(index, rows)
        x, y = margin + column * step, key_top + row * row_height
        draw.line((x, y, x + step - gutter, y), fill=RULE, width=1)
        middle = y + row_height / 2
        chip = round(body * 1.9)
        draw.rectangle(
            (x, middle - body * 0.72, x + chip, middle + body * 0.72), fill=colors[item.label]
        )
        write(draw, (x + chip / 2, middle), str(item.number), font(body), INK, "mm")
        name = fit(item.label, body, step - gutter - chip - body * 0.7, "text")
        if name:
            write(
                draw,
                (x + chip + body * 0.7, middle),
                name,
                text_font(name, body, "text"),
                INK,
                "lm",
            )
    if foot:
        write(
            draw,
            (margin, key_top + rows * row_height + foot),
            f"{len(items) - len(shown)} more objects are numbered on the picture",
            font(small, "text"),
            MUTED,
            "ls",
        )
    return sheet


def contact_sheet(
    pictures: list[tuple[str, Image.Image, Document]],
    colors: dict[str, str],
    first: int = 1,
    width: int = 1800,
) -> Image.Image:
    """Show up to SHEET annotated pictures together.

    :param pictures: Name, small picture and annotations of each image.
    :param colors: Shared label colors.
    :param first: Number of the first picture.
    :param width: Width of a sheet with four columns; fewer pictures make a narrower one.
    :returns: RGB sheet.
    """
    margin, gap, body = round(width * 0.045), round(width * 0.018), round(width * 0.0135)
    cell = (width - 2 * margin - 3 * gap) // 4
    photo, step = round(cell * 0.75), round(cell * 0.75) + round(body * 4.2)
    columns = min(4, len(pictures))
    width = 2 * margin + columns * cell + (columns - 1) * gap
    rows = -(-len(pictures) // columns)
    sheet = Image.new("RGB", (width, 2 * margin + rows * step), PAPER)
    draw = ImageDraw.Draw(sheet)
    for index, (name, image, document) in enumerate(pictures):
        row, column = divmod(index, columns)
        x, y = margin + column * (cell + gap), margin + row * step
        scale = min(cell / image.width, photo / image.height)
        small = image.resize(
            (max(1, round(image.width * scale)), max(1, round(image.height * scale))),
            Image.Resampling.LANCZOS,
        )
        items = figures(document)
        draw_figures(
            small,
            items,
            colors,
            scale=(small.width / document.image.width, small.height / document.image.height),
            tags=len(items) <= 20,
            names=False,
        )
        sheet.paste(small, (x, y + photo - small.height))
        number = str(first + index)
        line = y + photo + body
        write(draw, (x, line), number, font(body, "title"), INK, "lm")
        left = x + round(font(body, "title").getlength(number)) + round(body * 0.6)
        text = fit(name, body, cell - (left - x), "text")
        if text:
            face = text_font(text, body, "text")
            write(draw, (left, line), text, face, INK, "lm")
        count = f"{len(items)} object" + ("" if len(items) == 1 else "s")
        write(draw, (left, line + round(body * 1.4)), count, font(body, "text"), MUTED, "lm")
    return sheet
