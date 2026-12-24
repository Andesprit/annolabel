"""Discover raster sources without relabeling generated AnnoLabel bundles."""

import os
from pathlib import Path

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif"}
# Files that mark a directory as AnnoLabel output, not as source images.
MARKERS = {"packet.json", "tasks.json", "provenance.json", "plates.json"}


def discover_images(source: Path, output: Path | None = None) -> list[Path]:
    """Find unique sources recursively, excluding output and known generated bundles.

    :param source: Source directory.
    :param output: Destination to exclude, if it can lie inside the source.
    :returns: Sorted absolute image paths, deduplicated across symlink aliases.
    """
    images = set()

    def fail(error: OSError) -> None:
        raise error

    for root, directories, files in os.walk(source, onerror=fail):
        path = Path(root)
        if (
            (output is not None and path.resolve() == output)
            or not MARKERS.isdisjoint(files)
            or (path / "annotations/instances_default.json").is_file()
        ):
            directories.clear()
            continue
        for name in files:
            image = path / name
            if image.suffix.lower() in IMAGE_SUFFIXES and image.is_file():
                images.add(image.resolve())
    return sorted(images)
