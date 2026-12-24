"""Write one training dataset: copy or encode the images, then hand records to a format."""

import csv
import io
import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from annolabel.modules import coco, masks, png, voc, yolo
from annolabel.modules.files import publish, shown, write_json, write_text
from annolabel.modules.metadata import without_metadata
from annolabel.modules.parallel import parallel
from annolabel.modules.plate import Figure, figures
from annolabel.modules.validation import InputError
from annolabel.schemas.annotations import Document
from annolabel.services.images.base import ImageServiceBase


@dataclass(frozen=True)
class Record:
    """One exported image and its objects."""

    id: int
    source: Path
    document: Document
    figures: list[Figure]
    split: str
    path: str  # Relative to the dataset, with forward slashes.

    @property
    def name(self) -> str:
        """Filename without folders."""
        return self.path.rpartition("/")[2]

    @property
    def stem(self) -> str:
        """Filename without its extension."""
        return self.name.rpartition(".")[0]


@dataclass(frozen=True)
class Format:
    """How one format names its folders and writes its labels."""

    write: Callable[[Path, list[Record], dict[str, int]], str]
    image_dir: str  # May contain {split}.
    readme: str
    needs_split: bool = False
    needs_polygon: bool = False
    lines: bool = False  # Whether open lines can be written.


FORMATS = {
    "coco": Format(coco.write, "images/{split}", coco.README, lines=True),
    "yolo": Format(yolo.write_boxes, "images/{split}", yolo.README, needs_split=True),
    "yolo-seg": Format(
        yolo.write_polygons, "images/{split}", yolo.README, needs_split=True, needs_polygon=True
    ),
    "voc": Format(voc.write, "JPEGImages", voc.README, needs_split=True),
    "masks": Format(masks.write, "images/{split}", masks.README, needs_polygon=True),
}


def _splits(items: list[tuple[Path, Document]], val: float | None, needed: bool) -> list[str]:
    """Hold out an exact share, chosen by image content so it does not depend on names."""
    if val is None:
        return ["train" if needed else "default"] * len(items)
    if not 0 < val < 1:
        raise ValueError("--val must be a share between 0 and 1, for example 0.2")
    if len(items) < 2:
        raise ValueError("--val needs at least two labeled images")
    count = min(len(items) - 1, max(1, round(len(items) * val)))
    order = sorted(range(len(items)), key=lambda i: (items[i][1].image.sha256, i))
    held = set(order[:count])
    return ["val" if i in held else "train" for i in range(len(items))]


def _categories(
    items: list[tuple[Path, Document]], categories: list[str] | None
) -> tuple[list[str], dict[str, int]]:
    labels = sorted({a.label for _, doc in items for a in doc.annotations if a.kind != "label"})
    if categories is None:
        categories = labels
    if (
        not isinstance(categories, list)
        or any(not isinstance(name, str) or not name.strip() for name in categories)
        or len(categories) != len(set(categories))
    ):
        raise ValueError("categories must be a JSON array of unique nonempty label names")
    missing = set(labels) - set(categories)
    if missing:
        raise ValueError(f"category vocabulary is missing labels: {sorted(missing)}")
    return categories, {name: index for index, name in enumerate(categories, 1)}


def _reusable(data: bytes, keep: bool) -> tuple[str, bytes] | None:
    """Return extension and clean bytes when the original already shows the annotated pixels."""
    try:
        with Image.open(io.BytesIO(data)) as image:
            kind = image.format
            upright = image.getexif().get(0x0112, 1) == 1
            plain = image.mode == "RGB"
    except OSError:
        return None
    if not upright or not plain:
        return None
    extension = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp", "BMP": ".bmp"}.get(kind)
    if extension is None or not (keep or kind == "PNG"):
        return None
    clean = without_metadata(data, kind)
    return (extension, clean) if clean else None


def export_items(
    items: list[tuple[Path, Document]],
    output: str,
    categories: list[str] | None = None,
    *,
    image_service: ImageServiceBase,
    format: str = "coco",
    val: float | None = None,
    keep_images: bool | None = None,
) -> dict:
    """Write a portable dataset into a new output directory.

    :param items: Validated sources and annotation documents.
    :param output: New dataset directory.
    :param categories: Optional ordered vocabulary shared across datasets.
    :param image_service: Source reader supplied by the core facade.
    :param format: One of FORMATS.
    :param val: Optional share of images held out for validation.
    :param keep_images: Copy upright originals instead of encoding PNGs; COCO defaults to PNG.
    :returns: Dataset paths and annotation counts.
    """
    kind = FORMATS[format]
    if keep_images is None:
        keep_images = format != "coco"
    destination = Path(output).expanduser().absolute()
    if destination.exists() or destination.is_symlink():
        raise InputError(
            "OUTPUT_EXISTS",
            f"Output directory already exists: {shown(destination)}.",
            "Pass a new directory with --output; the existing directory was not replaced.",
        )
    categories, category_ids = _categories(items, categories)
    splits = _splits(items, val, kind.needs_split)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".annolabel-export-", dir=destination.parent))
    try:
        for split in set(splits):
            (temporary / kind.image_dir.format(split=split)).mkdir(parents=True, exist_ok=True)

        def write_image(index: int) -> Record:
            source, document = items[index]
            base = f"{kind.image_dir.format(split=splits[index])}/{index + 1:06d}"
            copy = _reusable(source.read_bytes(), keep_images)
            if copy:
                info = image_service.identify(source)
            else:
                image, info = image_service.load(source)
            if info != document.image:
                raise ValueError(f"source image changed during export: {source}")
            path = base + (copy[0] if copy else ".png")
            if copy:
                (temporary / path).write_bytes(copy[1])
            else:
                png.save(image, temporary / path)
            shapes = [f for f in figures(document) if kind.lines or not f.open]
            return Record(index + 1, source, document, shapes, splits[index], path)

        records = parallel(
            write_image,
            range(len(items)),
            pixels=max((d.image.width * d.image.height for _, d in items), default=0),
        )
        annotations = kind.write(temporary, records, category_ids)
        write_json(temporary / "categories.json", categories)
        write_json(temporary / "provenance.json", _provenance(records))
        classes = [
            [r.id, r.path, a.label, a.note or ""]
            for r in records
            for a in r.document.annotations
            if a.kind == "label"
        ]
        table = io.StringIO(newline="")
        writer = csv.writer(table)
        writer.writerow(["image_id", "file_name", "label", "note"])
        writer.writerows(classes)
        write_text(temporary / "classifications.csv", table.getvalue())
        write_text(temporary / "README.txt", kind.readme + _SHARED_README)
        if destination.exists() or destination.is_symlink():
            raise InputError(
                "OUTPUT_EXISTS",
                f"Output directory appeared while writing: {shown(destination)}.",
                "Pass a new directory with --output; the existing directory was not replaced.",
            )
        publish(temporary, destination)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
    result = {
        "format": format,
        "output": str(destination),
        "annotations": str(destination / annotations),
        "images": len(records),
        "objects": sum(len(r.figures) for r in records),
        "categories": len(categories),
        "classifications": len(classes),
    }
    if val is not None:
        result["splits"] = {name: splits.count(name) for name in ("train", "val")}
    boxes = sum(1 for r in records for f in r.figures if f.polygon is None)
    if kind.needs_polygon and boxes:
        some = "1 object has" if boxes == 1 else f"{boxes} objects have"
        result["warnings"] = [f"{some} only a box; {format} uses the box as the outline."]
    if left_out := sum(len(figures(r.document)) - len(r.figures) for r in records):
        some = "1 line is" if left_out == 1 else f"{left_out} lines are"
        result.setdefault("warnings", []).append(
            f"{some} not in this dataset, because {format} has no lines. coco and labelstudio do."
        )
    return result


_SHARED_README = (
    "Whole-image labels are in classifications.csv.\n"
    "Pictures carry no place, time or device data; the originals were not changed.\n"
    "provenance.json keeps source paths, object IDs and notes. Remove it before sharing if the\n"
    "paths are private.\n"
    "Reuse categories.json with --categories to keep class IDs the same in later exports.\n"
)


def _provenance(records: list[Record]) -> dict:
    result = {"images": [], "objects": []}
    for record in records:
        result["images"].append(
            {
                "image_id": record.id,
                "source": str(record.source),
                "sha256": record.document.image.sha256,
                "exported_file": record.path,
            }
        )
        members: dict[str, list] = {}
        for a in record.document.annotations:
            if a.kind != "label":
                members.setdefault(a.object_id, []).append(a.model_dump(mode="json"))
        for figure in record.figures:
            result["objects"].append(
                {
                    "annotation_id": len(result["objects"]) + 1,
                    "image_id": record.id,
                    "object_id": figure.key,
                    "source_annotations": members[figure.key],
                }
            )
    return result
