"""Find labels that are probably wrong, from geometry, names and the pixels under the outline.

These are hints for a second look, never proof. No model is used.
"""

import math
import statistics
from collections import Counter
from dataclasses import dataclass, field

from PIL import Image, ImageFilter, ImageOps

from annolabel.modules.plate import Figure

# Pixel checks run on a small copy: enough to see edges, and quick on huge photos.
CHECK_SIZE = 512
# A correction must raise the edge score (0 to 255) by this much, or it stays a guess.
GAIN = 45


@dataclass(frozen=True)
class Finding:
    """One thing to look at again."""

    code: str
    message: str
    fix: str
    objects: list[Figure] = field(default_factory=list)
    # The same correction for a program: remove, rename, scale, move or tighten.
    action: dict | None = None


def _iou(a: tuple, b: tuple) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    both = w * h
    return both / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - both)


def _area(box: tuple) -> float:
    return (box[2] - box[0]) * (box[3] - box[1])


def _name(figure: Figure) -> str:
    return f"{figure.number} ({figure.label})"


def _uses(count: int) -> str:
    return "used once" if count == 1 else f"used {count} times"


def check_geometry(figures: list[Figure], size: tuple[int, int]) -> list[Finding]:
    """Check the shapes of one image without looking at its pixels."""
    findings = []
    width, height = size
    if figures and min(size) > 4 and all(max(f.box) <= 1 for f in figures):
        return [
            Finding(
                "SHARES_NOT_PIXELS",
                "All coordinates are between 0 and 1. They look like shares of the picture.",
                f"Multiply every x by {width} and every y by {height}, then submit again.",
                figures,
                {"do": "scale", "x": width, "y": height},
            )
        ]
    figures = [f for f in figures if not f.open]
    for f in figures:
        x1, y1, x2, y2 = f.box
        if min(x2 - x1, y2 - y1) < 3:
            findings.append(
                Finding(
                    "TINY",
                    f"Object {_name(f)} is only {x2 - x1:g} x {y2 - y1:g} pixels.",
                    "Remove it, or draw it again if the object is larger.",
                    [f],
                    {"do": "remove", "objects": [f.key]},
                )
            )
        elif _area(f.box) >= 0.98 * width * height:
            findings.append(
                Finding(
                    "WHOLE_PICTURE",
                    f"Object {_name(f)} covers the whole picture.",
                    "Use a whole-image label if it describes the scene, or draw a tighter shape.",
                    [f],
                )
            )
        elif f.polygon:
            xs, ys = zip(*f.polygon)
            if _area((min(xs), min(ys), max(xs), max(ys))) < 0.7 * _area(f.box):
                findings.append(
                    Finding(
                        "LOOSE_BOX",
                        f"The box of object {_name(f)} is much larger than its outline.",
                        "Leave the box out to get the exact box of the outline.",
                        [f],
                        {"do": "tighten", "objects": [f.key]},
                    )
                )
    ordered = sorted(figures, key=lambda f: f.box[0])
    for i, a in enumerate(ordered):
        for b in ordered[i + 1 :]:
            if b.box[0] >= a.box[2]:
                break
            overlap = _iou(a.box, b.box)
            first, second = sorted((a, b), key=lambda f: f.number)
            if a.label == b.label and overlap > 0.8:
                findings.append(
                    Finding(
                        "DUPLICATE",
                        f"Objects {first.number} and {second.number} mark the same place as "
                        f"{first.label!r}.",
                        f"Remove object {second.number}, or fix its shape.",
                        [first, second],
                        {"do": "remove", "objects": [second.key]},
                    )
                )
            elif a.label != b.label and overlap > 0.9:
                findings.append(
                    Finding(
                        "TWO_LABELS",
                        f"Objects {_name(first)} and {_name(second)} mark the same place.",
                        "Keep the right label and remove the other object.",
                        [first, second],
                    )
                )
    return findings


def _edges(image: Image.Image) -> tuple[bytes, int, int, float]:
    scale = min(1.0, CHECK_SIZE / max(image.size))
    size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
    small = ImageOps.grayscale(image).resize(size, Image.Resampling.BOX, reducing_gap=2)
    small = small.filter(ImageFilter.GaussianBlur(1))
    # Equalized edge strength: 128 is an average place of this picture, 255 its strongest edge.
    edges = small.filter(ImageFilter.Kernel((3, 3), [-1, -1, -1, -1, 8, -1, -1, -1, -1], 4, 128))
    strength = edges.point(lambda value: min(255, abs(value - 128) * 4))
    strength = ImageOps.equalize(strength.filter(ImageFilter.GaussianBlur(1.5)))
    return strength.tobytes(), size[0], size[1], scale


def _samples(figure: Figure, scale: float, count: int = 48) -> list[tuple[float, float]]:
    x1, y1, x2, y2 = figure.box
    points = figure.polygon or ((x1, y1), (x2, y1), (x2, y2), (x1, y2))
    ring = [(x * scale, y * scale) for x, y in points]
    ring.append(ring[0])
    lengths = [math.dist(a, b) for a, b in zip(ring, ring[1:])]
    total = sum(lengths)
    result, edge, done = [], 0, 0.0
    for i in range(count):
        target = total * i / count
        while edge < len(lengths) - 1 and done + lengths[edge] < target:
            done += lengths[edge]
            edge += 1
        t = (target - done) / lengths[edge] if lengths[edge] else 0
        (ax, ay), (bx, by) = ring[edge], ring[edge + 1]
        result.append((ax + (bx - ax) * t, ay + (by - ay) * t))
    return result


def check_pixels(figures: list[Figure], image: Image.Image) -> list[Finding]:
    """See whether every outline sits on edges, or would after one common move or resize.

    An agent that measures a resized copy makes the same mistake for every object, so the
    outlines agree on one correction. Boxes mostly cross empty background, so only polygons
    are judged, and only when there are at least three.
    """
    shapes = [
        f for f in figures if f.polygon and min(f.box[2] - f.box[0], f.box[3] - f.box[1]) >= 8
    ]
    if len(shapes) < 3:
        return []
    shapes = sorted(shapes, key=lambda f: -_area(f.box))[:40]
    data, width, height, scale = _edges(image)
    rings = [_samples(f, scale) for f in shapes]

    # A third of the points is enough to search; the best places are judged with all points.
    rough = [ring[::3] for ring in rings]

    def score(factor: float = 1.0, dx: float = 0.0, dy: float = 0.0, shapes: list = rings) -> float:
        # The median object decides: one lucky or unlucky object changes nothing.
        values = []
        for ring in shapes:
            total = 0
            for x, y in ring:
                px, py = int(x * factor + dx), int(y * factor + dy)
                if 0 <= px < width and 0 <= py < height:
                    total += data[py * width + px]
            values.append(total / len(ring))
        return statistics.median(values)

    now = score()
    if now + GAIN >= 255:
        return []  # Already on edges: no correction could be better by enough.
    reach_x = max(x for ring in rings for x, _ in ring)
    reach_y = max(y for ring in rings for _, y in ring)
    limit = min(width / reach_x, height / reach_y, 8.0) * 1.01
    factors = []
    factor = 1.04
    while factor <= limit:
        factors.append(factor)
        factor *= 1.01
    ranked = sorted(factors, key=lambda f: -score(f, shapes=rough))[:12]
    best, best_factor = max([(now, 1.0), *((score(f), f) for f in ranked)])
    if best_factor > 1 and best > now + GAIN and best > 175:
        return [
            Finding(
                "MEASURED_ON_A_SMALLER_COPY",
                f"Every outline fits the picture better when it is {best_factor:.2f} times larger. "
                "The coordinates were probably measured on a resized copy.",
                f"Multiply all coordinates by about {best_factor:.2f}, then check the new view. The "
                f"picture is {image.width} x {image.height} pixels.",
                figures,
                {"do": "scale", "x": round(best_factor, 3), "y": round(best_factor, 3)},
            )
        ]
    radius = max(6, round(max(width, height) * 0.12))
    pad = radius + 5
    wide = width + 2 * pad
    around = ImageOps.expand(Image.frombytes("L", (width, height), data), pad).tobytes()

    def moved(shapes: list, across: range, down: range) -> dict[tuple[int, int], float]:
        """Score many moves at once: one slice of the picture holds a point under every dx."""
        tables = []
        for ring in shapes:
            places = [(int(y) + pad) * wide + int(x) + pad for x, y in ring]
            table: list[int] = []
            for dy in down:
                row = [place + dy * wide for place in places]
                cuts = [around[p + across.start : p + across.stop : across.step] for p in row]
                table.extend(map(sum, zip(*cuts)))
            tables.append([total / len(ring) for total in table])
        moves = [(dx, dy) for dy in down for dx in across]
        return dict(zip(moves, map(statistics.median, zip(*tables))))

    steps = range(-radius, radius + 1, 4)
    scores = moved(rough, steps, steps)
    ranked = sorted(scores, key=lambda m: -scores[m])[:12]
    best, best_move = max([(now, (0, 0)), *((score(1.0, *m), m) for m in ranked)])
    cx, cy = best_move
    near = moved(rings, range(cx - 4, cx + 5), range(cy - 4, cy + 5))
    for move, value in near.items():
        if value > best:
            best_move, best = move, value
    dx, dy = (round(v / scale) for v in best_move)
    if best > now + GAIN and best > 175 and math.hypot(*best_move) >= 4:
        parts = []
        if dx:
            parts.append(f"{abs(dx)} pixels {'right' if dx > 0 else 'left'}")
        if dy:
            parts.append(f"{abs(dy)} pixels {'down' if dy > 0 else 'up'}")
        words = " and ".join(parts)
        return [
            Finding(
                "ALL_SHIFTED",
                f"Every outline fits the picture better when it moves {words}.",
                f"Add {dx} to every x and {dy} to every y, then check the new view.",
                figures,
                {"do": "move", "x": dx, "y": dy},
            )
        ]
    return []


def _plain(label: str) -> str:
    words = label.casefold().replace("_", " ").replace("-", " ").split()
    text = " ".join(words)
    return text[:-1] if len(text) > 3 and text.endswith("s") and not text.endswith("ss") else text


def _one_typo(a: str, b: str) -> bool:
    """Tell whether one letter was added, removed, changed or swapped with its neighbor."""
    if abs(len(a) - len(b)) > 1 or min(len(a), len(b)) < 5:
        return False
    start = 0
    while start < min(len(a), len(b)) and a[start] == b[start]:
        start += 1
    x, y = a[start:], b[start:]
    return (
        x[1:] == y[1:]
        or x[1:] == y
        or x == y[1:]
        or (len(x) > 1 and x[:2] == y[:2][::-1] and x[2:] == y[2:])
    )


def similar_labels(labels: Counter) -> dict[str, str]:
    """Map rare spellings to the common label they probably mean."""
    ranked = sorted(labels, key=lambda name: (-labels[name], name))
    result = {}
    for i, rare in enumerate(ranked):
        for common in ranked[:i]:
            if common in result:
                continue
            if _plain(rare) == _plain(common) or (
                labels[common] >= 5 * labels[rare] and _one_typo(_plain(rare), _plain(common))
            ):
                result[rare] = common
                break
    return result


def check_set(images: list[tuple[list[Figure], tuple[int, int]]]) -> list[list[Finding]]:
    """Compare names and sizes over all images; returns findings per image."""
    result: list[list[Finding]] = [[] for _ in images]
    names = Counter(f.label for figures, _ in images for f in figures)
    similar = similar_labels(names)
    shares: dict[str, list[float]] = {}
    for figures, size in images:
        for f in figures:
            if f.open:
                continue
            shares.setdefault(f.label, []).append(math.log(_area(f.box) / (size[0] * size[1])))
    usual = {}
    for label, values in shares.items():
        if len(values) >= 8:
            middle = statistics.median(values)
            usual[label] = middle, statistics.median(abs(v - middle) for v in values) * 1.48
    for index, (figures, size) in enumerate(images):
        for name in dict.fromkeys(f.label for f in figures if f.label in similar):
            common = similar[name]
            result[index].append(
                Finding(
                    "SIMILAR_LABEL",
                    f"The label {name!r} ({_uses(names[name])}) looks like {common!r} "
                    f"({_uses(names[common])}).",
                    f"Use one name for both. {common!r} is the more common one.",
                    [f for f in figures if f.label == name],
                    {
                        "do": "rename",
                        "objects": [f.key for f in figures if f.label == name],
                        "label": common,
                    },
                )
            )
        for f in figures:
            if f.open or f.label not in usual:
                continue
            middle, spread = usual[f.label]
            distance = math.log(_area(f.box) / (size[0] * size[1])) - middle
            if abs(distance) > max(math.log(10), 4 * spread):
                word = "larger" if distance > 0 else "smaller"
                result[index].append(
                    Finding(
                        "UNUSUAL_SIZE",
                        f"Object {_name(f)} is {math.exp(abs(distance)):.0f} times {word} than a "
                        f"normal {f.label!r} in this set.",
                        "Look at it again: check the label and the shape.",
                        [f],
                    )
                )
    return result
