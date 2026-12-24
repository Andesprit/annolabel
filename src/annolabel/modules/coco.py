"""COCO instances: one record per object, with its box and optional polygon."""

from pathlib import Path
from typing import TYPE_CHECKING

from annolabel.modules.files import write_json

if TYPE_CHECKING:
    from annolabel.modules.dataset import Record

README = (
    "COCO instances: annotations/instances_*.json. The image root is images/ plus the same name,\n"
    "for example images/default/; COCO file_name is relative to that root.\n"
    "Images are in the annotation coordinate orientation (phone photos are already upright).\n"
    "One record per object. Polygons include segmentation; box-only objects omit it.\n"
    "Line objects carry their ordered points as COCO keypoints (visibility 2).\n"
    "Area is continuous polygon area, or box area for box-only objects.\n"
)


def polygon_area(points: tuple[tuple[float, float], ...]) -> float:
    """Return the continuous area of a simple polygon."""
    pairs = zip(points, points[1:] + points[:1])
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in pairs)) / 2


def write(root: Path, records: list["Record"], category_ids: dict[str, int]) -> str:
    """Write one instances file per split; annotation IDs are unique across all of them."""
    (root / "annotations").mkdir()
    files = {}
    for split in dict.fromkeys(r.split for r in records):
        files[split] = {
            "info": {"description": "Exported by AnnoLabel", "version": "1.0"},
            "licenses": [],
            "images": [],
            "annotations": [],
            "categories": [
                {"id": index, "name": name, "supercategory": ""}
                for name, index in category_ids.items()
            ],
        }
    annotation_id = 0
    for record in records:
        data = files[record.split]
        info = record.document.image
        data["images"].append(
            {
                "id": record.id,
                "file_name": record.name,
                "width": info.width,
                "height": info.height,
            }
        )
        for figure in record.figures:
            annotation_id += 1
            x1, y1, x2, y2 = figure.box
            item = {
                "id": annotation_id,
                "image_id": record.id,
                "category_id": category_ids[figure.label],
                "bbox": [x1, y1, x2 - x1, y2 - y1],
                "area": (x2 - x1) * (y2 - y1),
                "iscrowd": 0,
            }
            if figure.polygon:
                item["segmentation"] = [[value for point in figure.polygon for value in point]]
                item["area"] = polygon_area(figure.polygon)
            if figure.line:
                item["keypoints"] = [value for x, y in figure.line for value in (x, y, 2)]
                item["num_keypoints"] = len(figure.line)
            data["annotations"].append(item)
    for split, data in files.items():
        write_json(root / f"annotations/instances_{split}.json", data)
    return f"annotations/instances_{'train' if 'train' in files else 'default'}.json"
