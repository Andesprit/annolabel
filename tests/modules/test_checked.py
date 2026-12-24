"""A person's corrections survive later changes by an agent, and the other way around."""

from annolabel.modules.checked import join, kept, undone
from annolabel.schemas.page import Checked


def _box(key: str, label: str = "car", x: float = 0) -> dict:
    return {"key": key, "label": label, "box": [x, 0, x + 10, 10]}


def _record(*objects: dict, removed: tuple = ()) -> Checked:
    return Checked(image_sha256="", objects=list(objects), removed=list(removed))


def test_both_sides_are_kept_when_they_changed_different_objects() -> None:
    start = [_box("a"), _box("b", x=20), _box("c", x=40), _box("d", x=60)]
    mine = [_box("a", "van"), _box("b", x=20), _box("d", x=60), _box("new", x=80)]
    now = [_box("a"), _box("b", "wolf", 20), _box("c", x=40), _box("new", "tree", 99)]
    joined, conflicts = join([start], mine, now, None)
    assert not conflicts and joined == [
        _box("a", "van"),
        _box("b", "wolf", 20),
        _box("new", "tree", 99),
        _box("new-2", x=80),
    ]


def test_person_wins_over_an_agent_but_not_over_a_person() -> None:
    start, mine, now = [_box("a")], [_box("a", "van")], [_box("a", "bus")]
    assert join([start], mine, now, None) == (mine, [])
    _, conflicts = join([start], mine, now, _record(_box("a", "bus")))
    assert len(conflicts) == 1 and "'a'" in conflicts[0]


def test_taking_back_a_saved_change_works() -> None:
    start, saved = [_box("a"), _box("b", x=20)], [_box("a", "van")]
    assert join([start, saved], start, [*saved, _box("z", x=50)], None) == (
        [_box("a"), _box("z", x=50), _box("b", x=20)],
        [],
    )


def test_undone_names_every_lost_correction() -> None:
    record = _record(_box("a", "van"), removed=(_box("ghost", x=50),))
    before = [_box("a", "van"), _box("b", x=20)]
    assert kept(record, before) == before[:1]
    assert undone(record, before, [_box("a", "van")]) == []
    assert "'a'" in undone(record, before, [_box("a")])[0]
    assert "removed" in undone(record, before, [*before, _box("x", x=51)])[0]
    # Nothing is protected any more after someone changed it on purpose with a small command.
    assert undone(record, [_box("a")], []) == []
