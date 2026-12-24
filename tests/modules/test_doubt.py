"""The most doubtful labels are the wrong ones, on pictures whose truth is known."""

from annolabel.modules.doubt import look, rank
from annolabel.modules.plate import Figure
from annolabel.modules.sample import sample


def _figure(number: int, label: str, outline: list, note: str | None = None) -> Figure:
    xs, ys = zip(*outline)
    box = (min(xs), min(ys), max(xs), max(ys))
    return Figure(number, str(number), label, box, tuple(map(tuple, outline)), note)


def test_wrong_names_and_moved_outlines_come_first() -> None:
    looks, wrong = [], {}
    for picture in range(5):
        image, objects = sample(200 + picture)
        figures = []
        for number, item in enumerate(objects, 1):
            label, outline = item["label"], item["polygon"]
            if (picture, number) in {(1, 3), (3, 8)}:
                wrong[len(looks) + len(figures)] = label
                label = "berry" if label != "berry" else "oak leaf"
            if (picture, number) == (2, 5):
                wrong[len(looks) + len(figures)] = None
                outline = [[x + 35, y + 30] for x, y in outline]
            figures.append(_figure(number, label, outline))
        looks += look(figures, image)
    ranked = rank(looks)
    first = sorted(range(len(ranked)), key=lambda i: -ranked[i][0])[:6]
    assert set(wrong) <= set(first)
    for index, name in wrong.items():
        assert ranked[index][1]
        if name:
            assert ranked[index][2] == name and name in ranked[index][1]


def test_notes_and_neighbors_are_reasons() -> None:
    image, objects = sample(1)
    outline = objects[0]["polygon"]
    figures = [
        _figure(1, "leaf", outline),
        _figure(2, "leaf", [[x + 4, y] for x, y in outline]),
        _figure(3, "leaf", objects[5]["polygon"], "maybe a stone"),
    ]
    ranked = rank(look(figures, image))
    assert "Number 1" in ranked[1][1] and "maybe a stone" in ranked[2][1]
    assert rank([]) == [] and look([], image) == []
