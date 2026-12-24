"""Order labels by how likely they are wrong, with the reason in a few words.

Each label is compared with the others of the set: its size, its colors, and how well its
outline sits on the edges of the picture. No model is used, so this only sorts the work.
The page estimates how many wrong labels are left from what the person finds, not from here.
"""

import math
import statistics
from collections import Counter
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageStat

from annolabel.modules.checks import _area, _edges, _iou, _samples
from annolabel.modules.plate import Figure

# A label needs this many examples before one of them can look unusual.
ENOUGH = 5


@dataclass(frozen=True)
class Look:
    """What can be measured of one object without knowing what it is."""

    figure: Figure
    numbers: tuple[float, ...]  # Size, proportions and colors; empty for an open line.
    misfit: float  # How much better a slightly moved or resized outline fits, 0 to 255.
    crowded: int | None  # Number of another object of the same name in nearly the same place.


def _colors(figure: Figure, image: Image.Image) -> list[float]:
    x1, y1, x2, y2 = figure.box
    area = (math.floor(x1), math.floor(y1), math.ceil(x2), math.ceil(y2))
    size = (min(48, max(1, area[2] - area[0])), min(48, max(1, area[3] - area[1])))
    crop = image.resize(size, Image.Resampling.BOX, box=area, reducing_gap=1)
    mask = None
    if figure.polygon:
        sx, sy = size[0] / (area[2] - area[0]), size[1] / (area[3] - area[1])
        mask = Image.new("L", size, 0)
        points = [((x - area[0]) * sx, (y - area[1]) * sy) for x, y in figure.polygon]
        ImageDraw.Draw(mask).polygon(points, fill=255)
    stat = ImageStat.Stat(crop, mask)
    r, g, b = (v / 255 for v in stat.mean)
    return [(r + g + b) / 3, r - g, b - (r + g) / 2, statistics.fmean(stat.stddev) / 255]


def look(figures: list[Figure], image: Image.Image) -> list[Look]:
    """Measure every object of one picture."""
    if not figures:
        return []
    data, width, height, scale = _edges(image)
    result = []
    for f in figures:
        if f.open:
            result.append(Look(f, (), 0, None))
            continue
        ring = _samples(f, scale, 32)
        cx, cy = (f.box[0] + f.box[2]) / 2 * scale, (f.box[1] + f.box[3]) / 2 * scale
        w, h = (f.box[2] - f.box[0]) * scale, (f.box[3] - f.box[1]) * scale

        def score(size: float, dx: float, dy: float) -> float:
            total = 0
            for x, y in ring:
                px, py = int(cx + (x - cx) * size + dx), int(cy + (y - cy) * size + dy)
                total += data[min(max(py, 0), height - 1) * width + min(max(px, 0), width - 1)]
            return total / len(ring)

        tries = [(size, 0, 0) for size in (0.7, 0.8, 0.88, 1.12, 1.25, 1.4)]
        for far in (0.1, 0.2, 0.32):
            for i in range(8):
                angle = i * math.tau / 8
                tries.append((1, far * w * math.cos(angle), far * h * math.sin(angle)))
        misfit = max(score(*t) for t in tries) - score(1, 0, 0)
        crowded = next(
            (
                other.number
                for other in figures
                if other is not f
                and not other.open
                and other.label == f.label
                and _iou(other.box, f.box) > 0.45
            ),
            None,
        )
        share = _area(f.box) / (image.width * image.height)
        shape = [math.log(share), math.log((f.box[2] - f.box[0]) / (f.box[3] - f.box[1]))]
        result.append(Look(f, (*shape, *_colors(f, image)), misfit, crowded))
    return result


# Smallest spread that counts, for size, proportions, brightness, two hues and texture.
_FLOOR = (0.25, 0.15, 0.06, 0.04, 0.04, 0.03)


def _middle(rows: list[tuple[float, ...]]) -> list[tuple[float, float]]:
    result = []
    for values, floor in zip(zip(*rows), _FLOOR):
        middle = statistics.median(values)
        spread = statistics.median(abs(v - middle) for v in values) * 1.48
        result.append((middle, max(spread, floor)))
    return result


def _distance(row: tuple[float, ...], usual: list[tuple[float, float]]) -> float:
    return statistics.fmean(min(abs(v - m) / s, 6) for v, (m, s) in zip(row, usual))


def rank(looks: list[Look]) -> list[tuple[float, str, str | None]]:
    """Give every object a doubt from 0 to 1 and the strongest reason for it.

    :param looks: Objects of the whole set.
    :returns: Doubt, reason and a better name, if there is one, in the same order. The reason is
        empty when nothing is odd.
    """
    rows: dict[str, list[tuple[float, ...]]] = {}
    shapes = [item for item in looks if item.numbers]
    for item in shapes:
        rows.setdefault(item.figure.label, []).append(item.numbers)
    usual = {name: _middle(values) for name, values in rows.items() if len(values) >= ENOUGH}
    count = Counter(item.figure.label for item in looks)
    misfits = [item.misfit for item in shapes]
    normal = statistics.median(misfits) if misfits else 0
    spread = max(8, statistics.median(abs(m - normal) for m in misfits) * 1.48) if misfits else 1
    result = []
    for item in looks:
        name = item.figure.label
        signs: list[tuple[float, str]] = []
        better = ""
        if item.figure.note:
            signs.append((0.85, f"The agent left a note: {item.figure.note}"))
        if item.crowded is not None:
            signs.append((0.7, f"Number {item.crowded} is in almost the same place."))
        if item.numbers and name in usual:
            own = _distance(item.numbers, usual[name])
            others = [(_distance(item.numbers, u), n) for n, u in usual.items() if n != name]
            near, other = min(others, default=(math.inf, ""))
            if near < own:
                better = f"It looks more like {other}."
                signs.append((min(0.9, 0.35 + 0.3 * (own - near)), better))
            size = (item.numbers[0] - usual[name][0][0]) / usual[name][0][1]
            word = "large" if size > 0 else "small"
            if abs(size) > 3:
                signs.append((min(0.8, 0.12 * abs(size)), f"It is very {word} for {name}."))
            signs.append((min(0.6, 0.1 * own), f"It looks different from the other {name}."))
        elif item.numbers and usual and count[name] < ENOUGH:
            times = "one" if count[name] == 1 else str(count[name])
            signs.append((0.25, f"There {'is' if count[name] == 1 else 'are'} only {times} of it."))
        off = (item.misfit - normal) / spread if item.numbers else 0
        if off > 0:
            signs.append((min(0.85, 0.13 * off), "The outline may not sit on the edge."))
        doubt = 1 - math.prod(1 - weight for weight, _ in signs)
        weight, reason = max(signs, default=(0.0, ""))
        result.append(
            (
                round(doubt, 3),
                reason if weight >= 0.25 else "",
                other if better and reason == better else None,
            )
        )
    return result
