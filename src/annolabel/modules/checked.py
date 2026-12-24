"""Keep a person's corrections safe: join them with later labels, and find what would undo them."""

import json

from annolabel.schemas.page import Checked
from annolabel.schemas.workflow import ObjectInput


def object_key(item: dict | ObjectInput) -> str:
    """Identify one object by label and shape, however the numbers were written."""
    data = item if isinstance(item, dict) else item.model_dump()
    box, polygon, line = data.get("box"), data.get("polygon"), data.get("line")
    if polygon or line:
        xs, ys = zip(*(polygon or line))
        box = box or (min(xs), min(ys), max(xs), max(ys))
    return json.dumps(
        [
            data["label"],
            [round(float(v), 2) for v in box],
            [[round(float(v), 2) for v in p] for p in polygon] if polygon else None,
            [[round(float(v), 2) for v in p] for p in line] if line else None,
        ]
    )


def _overlap(a: dict | ObjectInput, b: dict | ObjectInput) -> float:
    # A straight line has a flat box, so both boxes grow a little.
    p, q = (
        [x1 - 1, y1 - 1, x2 + 1, y2 + 1]
        for x1, y1, x2, y2 in (json.loads(object_key(o))[1] for o in (a, b))
    )
    w, h = min(p[2], q[2]) - max(p[0], q[0]), min(p[3], q[3]) - max(p[1], q[1])
    if w <= 0 or h <= 0:
        return 0.0
    return w * h / ((p[2] - p[0]) * (p[3] - p[1]) + (q[2] - q[0]) * (q[3] - q[1]) - w * h)


def kept(record: Checked | None, objects: list[dict]) -> list[dict]:
    """Return the current objects that are still as the person left them."""
    if record is None:
        return []
    known = {(o.key, object_key(o)) for o in record.objects}
    return [o for o in objects if (o["key"], object_key(o)) in known]


def undone(record: Checked | None, before: list[dict], after: list[dict]) -> list[str]:
    """Say which corrections of a person a new snapshot would undo."""
    if record is None:
        return []
    new = {o["key"]: object_key(o) for o in after}
    problems = [
        f"object {o['key']!r} ({o['label']}) was checked by a person; keep it as it is"
        for o in kept(record, before)
        if new.get(o["key"]) != object_key(o)
    ]
    old = {o["key"] for o in before}
    problems.extend(
        f"object {o['key']!r} ({o['label']}) was removed by a person; leave it out"
        for o in after
        if o["key"] not in old
        and any(r.label == o["label"] and _overlap(r, o) > 0.8 for r in record.removed)
    )
    return problems


def join(
    bases: list[list[dict]], mine: list[dict], now: list[dict], record: Checked | None
) -> tuple[list[dict], list[str]]:
    """Put a person's changes on top of labels that changed after the page was made.

    :param bases: Objects when the page was made, and as this page saved them before.
    :param mine: Objects as the person left them.
    :param now: Objects as saved today.
    :param record: What a person checked before; those objects are never overruled.
    :returns: Joined objects, and objects that two people changed in different ways.
    """
    start = {o["key"]: object_key(o) for o in bases[0]}
    known: dict[str, set[str]] = {}
    for objects in bases:
        for o in objects:
            known.setdefault(o["key"], set()).add(object_key(o))
    wanted = {o["key"]: o for o in mine}
    checked = {o["key"] for o in kept(record, now)}
    result, conflicts = [], []
    for o in now:
        key = o["key"]
        me = wanted.pop(key, None)
        same = me is not None and object_key(me) == object_key(o)
        if key not in known:
            # Both sides added an object under one name.
            result.append(o)
            if me is not None and not same:
                taken = {x["key"] for x in [*now, *mine]}
                number = next(n for n in range(2, len(taken) + 3) if f"{key}-{n}" not in taken)
                result.append({**me, "key": f"{key}-{number}"})
        elif same:
            result.append(o)
        elif object_key(o) in known[key]:
            # Nobody else touched it, so the page is right, also when it was removed there.
            result.extend([me] if me is not None else [])
        elif me is not None and object_key(me) == start.get(key):
            result.append(o)
        elif key in checked:
            conflicts.append(f"object {key!r} ({o['label']}) was also corrected somewhere else")
        elif me is not None:
            result.append(me)
    # Left over: added in the page, or removed there or elsewhere. A removal by someone else
    # stands, unless the person changed the object or brought it back.
    back = [{o["key"] for o in objects} for objects in bases[1:]]
    result.extend(
        o
        for key, o in wanted.items()
        if object_key(o) != start.get(key) or any(key not in keys for keys in back)
    )
    return result, conflicts
