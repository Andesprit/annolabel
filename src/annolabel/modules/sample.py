"""Draw sample pictures whose exact outlines are known, so a first try needs no download."""

import math
import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter

SIZE = (1200, 800)
SCALE = 2  # Drawn larger and reduced, for smooth edges.
Outline = list[tuple[float, float]]


def _turn(points: Outline, angle: float, x: float, y: float) -> Outline:
    c, s = math.cos(angle), math.sin(angle)
    return [(x + px * c - py * s, y + px * s + py * c) for px, py in points]


def _long_leaf(size: float) -> Outline:
    top = [(t / 14, 0.2 * math.sin(math.pi * (t / 14) ** 0.8)) for t in range(15)]
    shape = top + [(t, -w) for t, w in reversed(top[1:-1])]
    return [((t - 0.5) * 2 * size, w * 2 * size) for t, w in shape]


def _oak_leaf(size: float) -> Outline:
    top = []
    for step in range(33):
        t = step / 32
        width = 0.33 * math.sin(math.pi * t**0.75) * (0.8 + 0.27 * math.cos(t * 8 * math.pi))
        top.append((t, max(0.012, width)))
    shape = top + [(t, -w) for t, w in reversed(top)]
    return [((t - 0.5) * 2 * size, w * 2 * size) for t, w in shape]


def _pebble(size: float, rng: random.Random) -> Outline:
    a, b, squash = rng.uniform(0, 6), rng.uniform(0, 6), rng.uniform(0.62, 0.82)
    points = []
    for step in range(36):
        angle = step * math.tau / 36
        radius = size * (1 + 0.05 * math.sin(2 * angle + a) + 0.03 * math.sin(3 * angle + b))
        points.append((radius * math.cos(angle), radius * squash * math.sin(angle)))
    return points


def _berry(size: float) -> Outline:
    return [
        (size * math.cos(i * math.tau / 28), size * math.sin(i * math.tau / 28)) for i in range(28)
    ]


COLORS = {
    "oak leaf": ["#a4551f", "#8a3f1d", "#b9742a"],
    "long leaf": ["#4f6b34", "#6d7d35", "#3f5d41"],
    "pebble": ["#6e7379", "#8c8379", "#4d5359"],
    "berry": ["#a01f2b", "#8a1838", "#b5302a"],
}


def _paper(rng: random.Random) -> Image.Image:
    """A warm sheet of paper with fine grain and a little light from one side."""
    width, height = SIZE[0] * SCALE, SIZE[1] * SCALE
    small = Image.new("L", (300, 200))
    small.putdata([rng.randrange(256) for _ in range(300 * 200)])
    grain = small.resize((width, height), Image.Resampling.BICUBIC)
    light = Image.linear_gradient("L").rotate(90).resize((width, height))
    tone = Image.blend(light, grain, 0.22)
    channels = [tone.point([low + v * (high - low) // 255 for v in range(256)]) for low, high in
                [(214, 240), (203, 230), (180, 208)]]  # fmt: skip
    return Image.merge("RGB", channels)


def _paint(picture: Image.Image, name: str, outline: Outline, turn: float, color: str) -> None:
    """Put one shaded object and its shadow on the picture."""
    points = [(x * SCALE, y * SCALE) for x, y in outline]
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    pad = 26 * SCALE
    x, y = int(min(xs)) - pad, int(min(ys)) - pad
    size = (int(max(xs)) + pad - x, int(max(ys)) + pad - y)
    local = [(px - x, py - y) for px, py in points]
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).polygon(local, fill=255)
    lift = 9 if name in {"pebble", "berry"} else 4
    shadow = ImageChops.offset(mask, lift * SCALE, lift * SCALE)
    shadow = shadow.filter(ImageFilter.GaussianBlur(lift * SCALE * 0.8)).point(
        lambda v: v * 5 // 10
    )
    picture.paste("#3a2c1c", (x, y), shadow)
    body = Image.new("RGB", size, color)
    if name in {"pebble", "berry"}:
        # Darker toward the far edge, with one soft highlight.
        ball = Image.radial_gradient("L").resize((int(size[0] * 1.25), int(size[1] * 1.25)))
        dark = ball.crop(
            (size[0] // 4, size[1] // 4, size[0] // 4 + size[0], size[1] // 4 + size[1])
        )
        body.paste("#140f12", mask=dark.point(lambda v: v * 6 // 10))
        shine = Image.new("L", size, 0)
        w, h = size[0] - 2 * pad, size[1] - 2 * pad
        left, top = pad + w * 0.24, pad + h * 0.17
        ImageDraw.Draw(shine).ellipse((left, top, left + w * 0.24, top + h * 0.2), fill=190)
        blur = w * (0.03 if name == "berry" else 0.09)
        body.paste("#fff6e8", mask=shine.filter(ImageFilter.GaussianBlur(blur)))
    else:
        draw = ImageDraw.Draw(body)
        cx, cy = sum(xs) / len(xs) - x, sum(ys) / len(ys) - y
        reach = math.dist(points[0], points[len(points) // 2]) / 2
        light = "#e3c48c" if name == "oak leaf" else "#b9c78a"
        for step in range(-4, 5):
            at = step / 5 * reach
            for side in (-1, 1):
                a = _turn([(at, 0), (at + reach * 0.3, side * reach * 0.36)], turn, cx, cy)
                draw.line(a, fill=light, width=SCALE)
        draw.line(_turn([(-reach, 0), (reach, 0)], turn, cx, cy), fill=light, width=2 * SCALE)
        body = Image.blend(Image.new("RGB", size, color), body, 0.55)
    picture.paste(body, (x, y), mask)


def sample(number: int) -> tuple[Image.Image, list[dict]]:
    """Draw one picture; the same number always gives the same picture.

    :param number: Which picture.
    :returns: Picture, and its objects with exact outlines.
    """
    rng = random.Random(number)
    names = ["oak leaf", "long leaf", "pebble", "berry"] * 3
    rng.shuffle(names)
    picture = _paper(rng)
    objects: list[dict] = []
    for index, name in enumerate(names):
        x = 150 + index % 4 * 300 + rng.uniform(-22, 22)
        y = 140 + index // 4 * 260 + rng.uniform(-18, 18)
        turn = rng.uniform(-0.6, 0.6) + rng.choice([0, math.pi])
        size = {"oak leaf": 112, "long leaf": 112, "pebble": 74, "berry": 34}[name]
        size *= rng.uniform(0.86, 1.08)
        shape = {
            "oak leaf": lambda: _oak_leaf(size),
            "long leaf": lambda: _long_leaf(size),
            "pebble": lambda: _pebble(size, rng),
            "berry": lambda: _berry(size),
        }[name]()
        outline = _turn(shape, turn, x, y)
        _paint(picture, name, outline, turn, rng.choice(COLORS[name]))
        objects.append(
            {
                "key": f"{name.replace(' ', '-')}-{index + 1}",
                "label": name,
                "polygon": [[round(px, 1), round(py, 1)] for px, py in outline],
            }
        )
    return picture.resize(SIZE, Image.Resampling.LANCZOS), objects
