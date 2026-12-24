"""Annotation document validation and legacy sidecar compatibility."""

import pytest
from pydantic import ValidationError

from annolabel.schemas.annotations import Document


def test_legacy_objects_keep_distinct_identities(document: Document) -> None:
    data = document.model_dump()
    data.update(
        version=1,
        annotations=[
            {"id": "a", "kind": "box", "label": "car", "points": [[1, 1], [10, 10]]},
            {"id": "b", "kind": "box", "label": "car", "points": [[20, 20], [40, 40]]},
        ],
    )
    result = Document.model_validate(data)
    assert result.version == 2
    assert [a.object_id for a in result.annotations] == ["a", "b"]
    assert data["version"] == 1 and "object_id" not in data["annotations"][0]


def test_linked_box_must_contain_polygon(document: Document) -> None:
    data = document.model_dump()
    data["annotations"] = [
        {
            "id": "box",
            "object_id": "one",
            "kind": "box",
            "label": "leaf",
            "points": [[1, 1], [10, 10]],
        },
        {
            "id": "polygon",
            "object_id": "one",
            "kind": "polygon",
            "label": "leaf",
            "points": [[1, 1], [20, 1], [1, 20]],
        },
    ]
    with pytest.raises(ValidationError, match="must contain"):
        Document.model_validate(data)


def test_fast_crossing_check_agrees_with_comparing_every_pair() -> None:
    import random

    from annolabel.schemas.annotations import _crosses_itself, _intersects

    def every_pair(p: list) -> bool:
        n = len(p)
        return any(
            _intersects(p[i], p[(i + 1) % n], p[j], p[(j + 1) % n])
            for i in range(n)
            for j in range(i + 2, n)
            if (i, j) != (0, n - 1)
        )

    rng, seen = random.Random(1), {True: 0, False: 0}
    for _ in range(4000):
        # A coarse grid makes touching corners, shared lines and vertical edges common.
        points = list({(float(rng.randrange(7)), float(rng.randrange(7))) for _ in range(6)})
        if rng.random() < 0.5:
            points.sort(key=lambda p: (p[0] - 3) * (p[1] + 1))
        expected = every_pair(points)
        assert _crosses_itself(points) == expected, points
        seen[expected] += 1
    assert min(seen.values()) > 200
