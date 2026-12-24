"""Open one image or every image of a folder, for commands that look at whole sets."""

from pathlib import Path

from annolabel.core.annolabel import AnnoLabel
from annolabel.modules.discovery import IMAGE_SUFFIXES, discover_images
from annolabel.modules.files import quote, shown
from annolabel.modules.parallel import parallel
from annolabel.modules.validation import InputError
from annolabel.services.images.base import ImageServiceBase, UnreadableImage
from annolabel.services.images.local import LocalImageService

SIDECAR = ".labels.json"


def labeled_sources(folder: Path) -> list[Path]:
    """Find every image that has a sidecar, by the sidecar's name."""
    found = {}
    for sidecar in sorted(folder.rglob("*" + SIDECAR)):
        image = sidecar.with_name(sidecar.name[: -len(SIDECAR)])
        if not image.exists():
            raise InputError(
                "IMAGE_MISSING",
                f"The labels {shown(sidecar)} have no image beside them.",
                f"Put {shown(image.name)} back in that folder, or move the labels file away.",
            )
        found[image.resolve()] = None
    return list(found)


def open_labeled(source: str, *, image_service: ImageServiceBase | None = None) -> list[AnnoLabel]:
    """Open one image, or all labeled images below a folder.

    :param source: Image or folder.
    :param image_service: Image reader; defaults to the local Pillow service.
    :returns: Opened images in path order.
    """
    service = image_service if image_service is not None else LocalImageService()
    path = Path(source).expanduser().resolve(strict=True)
    if not path.is_dir():
        return [AnnoLabel(str(path), image_service=service)]
    sources = labeled_sources(path)
    if not sources:
        raise InputError(
            "NO_ANNOTATIONS",
            f"No annotation sidecars found in input directory {shown(path)}.",
            f"Label the images first: annolabel task {quote(str(path))} --output NEW_TASKS, then "
            "annolabel submit NEW_TASKS/tasks.json --file ANNOTATIONS_JSON.",
        )
    return parallel(lambda p: AnnoLabel(str(p), image_service=service), sources)


def largest(kits: list[AnnoLabel]) -> int:
    """Pixels of the largest image, to decide how many fit in memory together."""
    return max((k.document.image.width * k.document.image.height for k in kits), default=0)


def skipped(error: UnreadableImage) -> dict:
    """Report one picture that was left out, without stopping the others."""
    return {"image": str(error.path), "error": str(error), "recovery": error.recovery}


def open_all(source: str) -> tuple[Path, list[AnnoLabel], list[dict]]:
    """Open every image of a folder, labeled or not.

    :param source: Image or folder.
    :returns: The folder the names are relative to, the opened images, and the unreadable ones.
    """
    path = Path(source).expanduser().resolve(strict=True)
    if not path.is_dir():
        return path.parent, [AnnoLabel(str(path))], []
    images = set(discover_images(path))
    images.update(labeled_sources(path))
    if not images:
        raise InputError(
            "NO_IMAGES",
            f"No images found in {shown(path)}.",
            "Pass a folder with images ending in " + ", ".join(sorted(IMAGE_SUFFIXES)) + ".",
        )

    def one(image: Path) -> AnnoLabel | UnreadableImage:
        try:
            return AnnoLabel(str(image))
        except UnreadableImage as error:
            return error

    opened = parallel(one, sorted(images))
    bad = [k for k in opened if isinstance(k, UnreadableImage)]
    if len(bad) == len(opened):
        raise bad[0]
    return path, [k for k in opened if isinstance(k, AnnoLabel)], [skipped(e) for e in bad]
