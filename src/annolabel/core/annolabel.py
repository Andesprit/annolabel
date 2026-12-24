"""Local annotation operations exposed to the CLI."""

import os
import tempfile
from functools import cached_property
from pathlib import Path
from uuid import uuid4

from PIL import Image

from annolabel.core.inputs import read_model
from annolabel.modules import png
from annolabel.modules.batch import snapshot
from annolabel.modules.checked import undone
from annolabel.modules.files import shared_mode, shown, write_whole
from annolabel.modules.images import polygon_mask, render
from annolabel.modules.plate import figures
from annolabel.modules.validation import InputError
from annolabel.schemas.annotations import Annotation, Document, ImageInfo, Point
from annolabel.schemas.page import Checked
from annolabel.services.images.base import ImageServiceBase
from annolabel.services.images.local import LocalImageService

CHECKED = ".checked.json"


def _changed_source(path: Path, saved: ImageInfo, found: ImageInfo) -> InputError:
    if saved.sha256 == found.sha256 and saved.file != found.file:
        return InputError(
            "SOURCE_RENAMED",
            f"The image differs from its annotation sidecar: it is named {shown(found.file)}, but the "
            f"labels were saved for {shown(saved.file)}. The pixels are the same.",
            f"Rename both files back to {shown(saved.file)} and {shown(saved.file + '.labels.json')}, "
            f'or change "file" to {shown(found.file)} in {shown(str(path) + ".labels.json")}.',
        )
    return InputError(
        "SOURCE_CHANGED",
        f"The image {shown(path)} differs from its annotation sidecar: it was edited or replaced "
        f"after labeling (labels are for {saved.width} x {saved.height}, "
        f"the image is {found.width} x {found.height}).",
        f"Restore the original image, or move {shown(str(path) + '.labels.json')} away to start again.",
    )


class AnnoLabel:
    """Open an image and its optional sidecar without modifying either.

    :param image_path: Source image filename.
    :param image_service: Image reader; defaults to the local Pillow service.
    """

    def __init__(self, image_path: str, *, image_service: ImageServiceBase | None = None) -> None:
        self.image_service = image_service if image_service is not None else LocalImageService()
        self.path = Path(image_path).expanduser().resolve(strict=True)
        self.sidecar = self.path.with_name(self.path.name + ".labels.json")
        info = self.image_service.identify(self.path)
        self._saved = self.sidecar.read_bytes() if self.sidecar.exists() else None
        if self._saved is not None:
            self.document = read_model(
                str(self.sidecar),
                Document,
                "annotation sidecar",
                "Restore or repair the named .labels.json sidecar before editing; existing annotations were not changed.",
            )
            if self.document.image != info:
                raise _changed_source(self.path, self.document.image, info)
        else:
            self.document = Document(image=info)

    @cached_property
    def image(self) -> Image.Image:
        """Oriented RGB pixels, decoded on first use."""
        image, info = self.image_service.load(self.path)
        if info != self.document.image:
            raise ValueError(f"source image changed while it was open: {self.path}")
        return image

    def release(self) -> None:
        """Forget decoded pixels, so a large folder does not stay in memory."""
        self.__dict__.pop("image", None)

    def check_unchanged(self) -> None:
        """Detect another writer since this object was opened; this is not a lock."""
        saved = self.sidecar.read_bytes() if self.sidecar.exists() else None
        if (
            saved != self._saved
            or self.image_service.identify(self.path).sha256 != self.document.image.sha256
        ):
            raise ValueError("source annotations changed during apply; prepare again")

    @cached_property
    def checked(self) -> Checked | None:
        """What a person confirmed or corrected in this image, if anyone did."""
        path = self.path.with_name(self.path.name + CHECKED)
        if not path.exists():
            return None
        record = read_model(
            str(path),
            Checked,
            "record of checked labels",
            "Restore the file, or move it away; then labels a person checked are no longer protected.",
        )
        return record if record.image_sha256 == self.document.image.sha256 else None

    def save_checked(self, record: Checked) -> None:
        """Remember what a person checked."""
        write_whole(
            self.path.with_name(self.path.name + CHECKED),
            (record.model_dump_json(indent=1, exclude_none=True) + "\n").encode(),
        )
        self.__dict__["checked"] = record

    def guard_checked(self, document: Document, replace: bool = False) -> None:
        """Refuse a snapshot that would undo the corrections of a person."""
        if replace or self.checked is None:
            return
        problems = undone(
            self.checked, snapshot(self.document)["objects"], snapshot(document)["objects"]
        )
        if problems:
            raise InputError(
                "CHECKED_BY_A_PERSON",
                f"This would undo {len(problems)} corrections made by a person. Nothing was saved.",
                "Copy the named objects without changes from the current labels, or leave this image "
                "out. Only when the person asks to throw their corrections away, add "
                "--replace-checked.",
                problems,
            )

    def info(self) -> dict:
        """Return source dimensions, annotation data, and sidecar location."""
        return {
            "image_path": str(self.path),
            "sidecar": str(self.sidecar),
            **self.document.model_dump(mode="json"),
        }

    def _save(self, annotations: list[Annotation]) -> None:
        document = Document(image=self.document.image, annotations=annotations)
        data = (document.model_dump_json(indent=2) + "\n").encode()
        # Same-directory replace prevents partially written annotation documents.
        fd, temporary = tempfile.mkstemp(prefix=".annolabel-", dir=self.sidecar.parent)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            mode = self.sidecar.stat().st_mode & 0o777 if self.sidecar.exists() else shared_mode()
            os.chmod(temporary, mode)
            os.replace(temporary, self.sidecar)
        finally:
            Path(temporary).unlink(missing_ok=True)
        self._saved = data
        self.document = document

    def annotate(
        self,
        kind: str,
        label: str,
        points: list[Point],
        annotation_id: str | None = None,
        note: str | None = None,
        object_id: str | None = None,
    ) -> dict:
        """Add an annotation, or replace an existing ID when supplied."""
        existing = self.document.annotations
        if annotation_id is not None and not any(a.id == annotation_id for a in existing):
            raise ValueError(f"annotation ID not found: {annotation_id}")
        previous = next((a for a in existing if a.id == annotation_id), None)
        if object_id is not None and not any(a.object_id == object_id for a in existing):
            raise ValueError(f"object ID not found: {object_id}")
        if previous and object_id is None and kind != "label":
            object_id = previous.object_id
        annotation = Annotation(
            id=annotation_id or uuid4().hex[:8],
            kind=kind,
            label=label,
            points=points,
            note=note,
            object_id=object_id,
        )
        if annotation_id:
            updated = [
                annotation
                if a.id == annotation_id
                else a.model_copy(update={"label": label})
                if annotation.object_id is not None and a.object_id == annotation.object_id
                else a
                for a in existing
            ]
        else:
            updated = [*existing, annotation]
        self._save(updated)
        return {"sidecar": str(self.sidecar), "annotation": annotation.model_dump(mode="json")}

    def link(self, annotation_ids: list[str]) -> dict:
        """Join existing shapes into the first selected shape’s object."""
        if len(set(annotation_ids)) < 2:
            raise ValueError("link requires at least two different annotation IDs")
        by_id = {a.id: a for a in self.document.annotations}
        if any(i not in by_id for i in annotation_ids):
            raise ValueError(
                f"annotation IDs not found: {[i for i in annotation_ids if i not in by_id]}; available IDs: {list(by_id)}"
            )
        selected = [by_id[i] for i in annotation_ids]
        if any(a.kind == "label" for a in selected):
            raise ValueError("whole-image labels cannot be linked to objects")
        groups = {a.object_id for a in selected}
        object_id = selected[0].object_id
        updated = [
            a.model_copy(update={"object_id": object_id}) if a.object_id in groups else a
            for a in self.document.annotations
        ]
        self._save(updated)
        return {
            "sidecar": str(self.sidecar),
            "object_id": object_id,
            "annotation_ids": [a.id for a in updated if a.object_id == object_id],
        }

    def remove(self, annotation_id: str) -> dict:
        """Remove exactly one existing annotation by ID."""
        updated = [a for a in self.document.annotations if a.id != annotation_id]
        if len(updated) == len(self.document.annotations):
            raise ValueError(f"annotation ID not found: {annotation_id}")
        self._save(updated)
        return {"sidecar": str(self.sidecar), "removed": annotation_id}

    def check_output(self, destination: Path) -> None:
        """Refuse a picture path that would replace the source or its labels."""
        for protected in [self.path, self.sidecar]:
            if destination.resolve() == protected.resolve() or (
                destination.exists() and protected.exists() and destination.samefile(protected)
            ):
                raise ValueError("output must not overwrite the source image or annotation sidecar")
        if destination.suffix.lower() != ".png":
            raise ValueError("output must end with .png")

    def export_image(
        self, output: str, *, grid: int = 0, annotation_id: str | None = None, force: bool = False
    ) -> dict:
        """Write a preview or polygon mask as PNG, protecting source files."""
        destination = Path(output).expanduser().absolute()
        self.check_output(destination)
        result = (
            polygon_mask(self.document, annotation_id)
            if annotation_id
            else render(self.image, self.document, grid)
        )
        write_whole(destination, png.encode(result), replace=force)
        return {
            "output": str(destination),
            "width": result.width,
            "height": result.height,
            "kind": "mask" if annotation_id else "preview",
            **(
                {}
                if annotation_id
                else {
                    "objects": [
                        {"number": f.number, "label": f.label, "object_id": f.key}
                        for f in figures(self.document)
                    ]
                }
            ),
        }
