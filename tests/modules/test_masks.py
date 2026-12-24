"""Masks cover exactly the pixels of an outline."""

import random

import pytest
from PIL import Image, ImageDraw
from pycocotools import mask as coco

from annolabel.modules.masks import fill


def _pixels(points: list, size: tuple[int, int]) -> Image.Image:
    image = Image.new("L", size, 0)
    fill(ImageDraw.Draw(image), points, 1)
    return image


def test_rectangle_is_not_one_pixel_too_large() -> None:
    image = _pixels([(10, 20), (30, 20), (30, 25), (10, 25)], (50, 50))
    assert image.getbbox() == (10, 20, 30, 25) and sum(image.tobytes()) == 100


@pytest.mark.parametrize("seed", range(20))
def test_agrees_with_even_odd_at_pixel_centers(seed: int) -> None:
    rng = random.Random(seed)
    points = [(rng.uniform(0, 30), rng.uniform(0, 30)) for _ in range(rng.randint(3, 9))]
    pairs = list(zip(points, points[1:] + points[:1]))

    def inside(x: float, y: float) -> bool:
        hits = [
            ax + (y - ay) * (bx - ax) / (by - ay)
            for (ax, ay), (bx, by) in pairs
            if (ay > y) != (by > y)
        ]
        return sum(hit > x for hit in hits) % 2 == 1

    expected = [int(inside(x + 0.5, y + 0.5)) for y in range(30) for x in range(30)]
    assert list(_pixels(points, (30, 30)).tobytes()) == expected


def test_same_area_as_the_coco_reader() -> None:
    points = [(5, 5), (25, 5), (25, 17), (5, 17)]
    ring = coco.frPyObjects([[v for p in points for v in p]], 30, 30)
    assert coco.area(ring)[0] == sum(_pixels(points, (30, 30)).tobytes())


def test_object_thinner_than_a_pixel_is_kept() -> None:
    assert _pixels([(5.1, 5.1), (9, 5.1), (9, 5.3)], (20, 20)).getbbox()
