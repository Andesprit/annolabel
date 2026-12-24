"""Ultralytics YOLO text labels, as boxes or as polygons."""

import json
from pathlib import Path
from typing import TYPE_CHECKING

from annolabel.modules.files import write_text

if TYPE_CHECKING:
    from annolabel.modules.dataset import Record

README = (
    "YOLO dataset: pass data.yaml to your trainer. Class numbers start at 0.\n"
    "labels/ mirrors images/. Values are shares of the image width and height.\n"
    "An empty label file means the image has no objects.\n"
)


def _write(
    root: Path, records: list["Record"], category_ids: dict[str, int], polygons: bool
) -> str:
    for split in {r.split for r in records}:
        (root / "labels" / split).mkdir(parents=True)
    for record in records:
        width, height = record.document.image.width, record.document.image.height
        lines = []
        for figure in record.figures:
            x1, y1, x2, y2 = figure.box
            if polygons:
                points = figure.polygon or ((x1, y1), (x2, y1), (x2, y2), (x1, y2))
                values = [v for x, y in points for v in (x / width, y / height)]
            else:
                values = [
                    (x1 + x2) / 2 / width,
                    (y1 + y2) / 2 / height,
                    (x2 - x1) / width,
                    (y2 - y1) / height,
                ]
            numbers = " ".join(f"{value:.6f}" for value in values)
            lines.append(f"{category_ids[figure.label] - 1} {numbers}\n")
        write_text(root / "labels" / record.split / f"{record.stem}.txt", "".join(lines))
    held = any(r.split == "val" for r in records)
    # Trainers need a val folder; without a split it is the training set, which the note says.
    text = "train: images/train\n" + (
        "val: images/val\n"
        if held
        else "val: images/train  # No split was asked for: export with --val 0.2 to hold images out.\n"
    )
    text += "names:\n" + "".join(
        f"  {index - 1}: {json.dumps(name, ensure_ascii=False)}\n"
        for name, index in category_ids.items()
    )
    write_text(root / "data.yaml", text)
    return "data.yaml"


def write_boxes(root: Path, records: list["Record"], category_ids: dict[str, int]) -> str:
    """Write class, center and size for each object."""
    return _write(root, records, category_ids, polygons=False)


def write_polygons(root: Path, records: list["Record"], category_ids: dict[str, int]) -> str:
    """Write class and outline for each object."""
    return _write(root, records, category_ids, polygons=True)
