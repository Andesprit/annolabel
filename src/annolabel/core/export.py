"""Resolve source files and invoke the default dataset exporter."""

from annolabel.core.collection import open_labeled
from annolabel.core.inputs import read_categories
from annolabel.modules.dataset import export_items
from annolabel.modules.labelstudio import export_labelstudio
from annolabel.services.images.base import ImageServiceBase
from annolabel.services.images.local import LocalImageService


def export_dataset(
    source: str,
    output: str,
    categories_file: str | None = None,
    *,
    format: str = "coco",
    val: float | None = None,
    keep_images: bool | None = None,
    document_root: str = ".",
    image_service: ImageServiceBase | None = None,
) -> dict:
    """Export one image or recursively discovered annotation sidecars.

    :param source: Image or directory containing sidecars.
    :param output: New dataset directory.
    :param categories_file: Optional ordered category vocabulary.
    :param format: Dataset format; see modules.dataset.FORMATS, or labelstudio.
    :param val: Optional share of images held out for validation.
    :param keep_images: Copy upright originals instead of encoding PNGs.
    :param document_root: Folder that Label Studio serves; only for labelstudio.
    :param image_service: Image reader; defaults to the local Pillow service.
    :returns: Export receipt and dataset paths.
    """
    service = image_service if image_service is not None else LocalImageService()
    items = [(kit.path, kit.document) for kit in open_labeled(source, image_service=service)]
    empty = [str(p) for p, doc in items if all(a.kind == "label" for a in doc.annotations)]
    warnings = []
    if empty:
        more = f" and {len(empty) - 3} more" if len(empty) > 3 else ""
        warnings.append(
            f"{len(empty)} of {len(items)} images have zero objects: {', '.join(empty[:3])}{more}. "
            "Check that they are really empty before training."
        )
    if format == "labelstudio":
        if val is not None or keep_images is not None or categories_file:
            raise ValueError("labelstudio does not use --val, --images or --categories")
        result = export_labelstudio(items, output, document_root)
    else:
        categories = read_categories(categories_file) if categories_file else None
        result = export_items(
            items,
            output,
            categories,
            image_service=service,
            format=format,
            val=val,
            keep_images=keep_images,
        )
    if warnings:
        result["warnings"] = warnings + result.get("warnings", [])
    return result
