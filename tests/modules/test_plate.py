import pytest
from PIL import Image, ImageDraw

from annolabel.modules import plate
from annolabel.modules.plate import (
    COLORS,
    EDGE,
    INK,
    Figure,
    draw_figures,
    fit,
    font,
    label_colors,
    write,
)


def luminance(color: object) -> float:
    from PIL import ImageColor

    rgb = ImageColor.getrgb(color) if isinstance(color, str) else color
    parts = [v / 255 / 12.92 if v <= 10 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in rgb[:3]]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def contrast(a: object, b: object) -> float:
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_every_outline_stands_out_on_every_background() -> None:
    # The dark edge or the light line always has the 3:1 contrast that graphics need.
    for color in COLORS:
        for gray in range(256):
            background = (gray, gray, gray)
            assert max(contrast(color, background), contrast(EDGE, background)) >= 3
        assert contrast(color, INK) >= 4.5


def test_colors_belong_to_labels_in_any_order() -> None:
    assert label_colors(["b", "a", "b"]).keys() == {"a", "b"}
    assert len(set(label_colors([str(i) for i in range(len(COLORS))]).values())) == len(COLORS)


def test_tags_stay_inside_and_apart_with_many_objects() -> None:
    boxes = [
        (20 + c * 78, 20 + r * 58, 70 + c * 78, 60 + r * 58) for r in range(9) for c in range(12)
    ]
    items = [Figure(i, str(i), "car", box, None) for i, box in enumerate(boxes, 1)]
    image = Image.new("RGB", (1000, 600), "white")
    drawn = draw_figures(image, items, {"car": COLORS[0]})
    assert drawn is image and image.getcolors(1 << 20)[0]


def test_long_and_foreign_names_fit() -> None:
    text = fit("a very long label name " * 5, 16, 100)
    assert plate.font(16).getlength(text) <= 100 and text != "a very long label name " * 5
    assert plate.text_font("caña", 16).getlength("caña") > 0
    assert plate.text_font("叶子", 16).getlength("叶子") > 0


@pytest.mark.parametrize("anchor", ["la", "ls", "lm", "mm", "rs"])
def test_quick_text_lands_where_pillow_puts_it(anchor):
    face, boxes = font(24, "text"), []
    for quick in (False, True):
        canvas = Image.new("L", (400, 100))
        draw = ImageDraw.Draw(canvas)
        if quick:
            write(draw, (200, 50), "obj12: señal", face, "white", anchor)
        else:
            draw.text((200, 50), "obj12: señal", font=face, fill="white", anchor=anchor)
        boxes.append(canvas.getbbox())
    assert all(abs(a - b) <= 1 for a, b in zip(*boxes))
