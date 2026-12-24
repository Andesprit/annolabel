from collections import Counter

import pytest
from PIL import Image

from annolabel.modules.checks import check_geometry, check_pixels, check_set, similar_labels
from annolabel.modules.plate import Figure
from annolabel.modules.sample import sample


def figure(number: int, label: str, points: list) -> Figure:
    xs, ys = zip(*points)
    return Figure(
        number, f"o{number}", label, (min(xs), min(ys), max(xs), max(ys)), tuple(map(tuple, points))
    )


def drawn(number: int, factor: float = 1, dx: float = 0, dy: float = 0) -> tuple:
    picture, objects = sample(number)
    return picture, [
        figure(i, o["label"], [(x * factor + dx, y * factor + dy) for x, y in o["polygon"]])
        for i, o in enumerate(objects, 1)
    ]


def square(x: float, y: float, side: float) -> list:
    return [(x, y), (x + side, y), (x + side, y + side), (x, y + side)]


@pytest.mark.parametrize("number", range(1, 7))
def test_good_outlines_raise_no_alarm(number: int) -> None:
    picture, items = drawn(number)
    assert check_pixels(items, picture) == [] and check_geometry(items, picture.size) == []


@pytest.mark.parametrize("factor", [0.4, 0.62, 0.85])
def test_resized_copy_is_found_with_its_factor(factor: float) -> None:
    picture, items = drawn(1, factor)
    (finding,) = check_pixels(items, picture)
    assert finding.code == "MEASURED_ON_A_SMALLER_COPY"
    assert finding.action["x"] * factor == pytest.approx(1, abs=0.02)


def test_common_shift_is_found_with_its_distance() -> None:
    picture, items = drawn(1, 1, 40, -22)
    (finding,) = check_pixels(items, picture)
    assert finding.code == "ALL_SHIFTED"
    assert finding.action["x"] == pytest.approx(-40, abs=4)
    assert finding.action["y"] == pytest.approx(22, abs=4)


def test_pixels_are_not_judged_without_enough_outlines_or_edges() -> None:
    picture, items = drawn(1, 0.62)
    assert check_pixels(items[:2], picture) == []
    assert check_pixels(items, Image.new("RGB", picture.size, "white")) == []


def test_geometry_mistakes() -> None:
    size = (100, 100)
    items = [
        figure(1, "car", square(10, 10, 30)),
        figure(2, "car", square(11, 11, 30)),
        figure(3, "dog", square(60, 60, 30)),
        figure(4, "cat", square(60, 60, 30)),
        figure(5, "dot", square(50, 5, 2)),
        figure(6, "all", square(0, 0, 100)),
    ]
    loose = Figure(7, "o7", "leaf", (45, 5, 95, 55), tuple(square(50, 10, 10)))
    codes = {f.code: [o.number for o in f.objects] for f in check_geometry([*items, loose], size)}
    assert codes == {
        "DUPLICATE": [1, 2],
        "TWO_LABELS": [3, 4],
        "TINY": [5],
        "WHOLE_PICTURE": [6],
        "LOOSE_BOX": [7],
    }
    (shares,) = check_geometry([figure(1, "car", square(0.1, 0.1, 0.5))], (640, 480))
    assert shares.code == "SHARES_NOT_PIXELS"
    assert shares.action == {"do": "scale", "x": 640, "y": 480}


def test_similar_labels() -> None:
    names = Counter({"pebble": 9, "peble": 1, "Pebble": 2, "car": 9, "cat": 1, "stop sign": 8})
    names["stop_signs"] = 1
    assert similar_labels(names) == {
        "peble": "pebble",
        "Pebble": "pebble",
        "stop_signs": "stop sign",
    }
    # Two real words that differ by one letter and are both common stay apart.
    assert similar_labels(Counter({"mouse": 9, "house": 8})) == {}


def test_set_names_the_odd_label_and_the_odd_size() -> None:
    many = [figure(i, "pebble", square(10, 10, 20 + i % 3)) for i in range(1, 10)]
    odd = [figure(1, "pebble", square(0, 0, 95)), figure(2, "peble", square(10, 10, 20))]
    first, second = check_set([(many, (100, 100)), (odd, (100, 100))])
    assert first == []
    assert {f.code for f in second} == {"SIMILAR_LABEL", "UNUSUAL_SIZE"}
    assert "used once" in next(f.message for f in second if f.code == "SIMILAR_LABEL")
