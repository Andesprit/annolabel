"""Set annotated images as plates to share."""

import shutil
import tempfile
from pathlib import Path

from annolabel.core.annolabel import AnnoLabel
from annolabel.core.collection import largest, open_labeled
from annolabel.modules import png
from annolabel.modules.files import publish, shown, write_json, write_whole
from annolabel.modules.parallel import parallel
from annolabel.modules.plate import SHEET, contact_sheet, figures, label_colors, plate
from annolabel.modules.validation import InputError


def make_plates(source: str, output: str, *, title: str | None = None, force: bool = False) -> dict:
    """Write one plate for an image, or a folder of plates with contact sheets.

    :param source: Labeled image, or a folder of them.
    :param output: PNG for one image; new directory for a folder.
    :param title: Title of a single plate; the filename by default.
    :param force: Whether to replace an existing PNG.
    :returns: Paths of the finished pictures.
    """
    destination = Path(output).expanduser().absolute()
    folder = Path(source).expanduser().is_dir()
    kits = open_labeled(source)
    colors = label_colors([f.label for kit in kits for f in figures(kit.document)])
    if not folder:
        kit = kits[0]
        if not kit.document.annotations:
            raise InputError(
                "NO_ANNOTATIONS",
                f"{shown(kit.path)} has no labels yet.",
                "Label it first with annolabel task and annolabel submit.",
            )
        kit.check_output(destination)
        picture = plate(kit.image, kit.document, title or kit.path.name, colors=colors)
        write_whole(destination, png.encode(picture), replace=force)
        return {"plate": str(destination), "width": picture.width, "height": picture.height}
    if destination.exists():
        raise InputError(
            "OUTPUT_EXISTS",
            f"Output directory already exists: {shown(destination)}.",
            "Pass a new directory with --output; the existing directory was not replaced.",
        )
    root = Path(source).expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".annolabel-plates-", dir=destination.parent))
    try:

        def one(item: tuple[int, AnnoLabel]) -> tuple:
            number, kit = item
            name = kit.path.relative_to(root).as_posix()
            picture = plate(kit.image, kit.document, name, colors=colors)
            filename = f"{number:06d}-{kit.path.stem}.png"
            png.save(picture, temporary / filename)
            small = kit.image.copy()
            small.thumbnail((720, 720))
            kit.release()
            return filename, name, small, kit.document

        names, sheets = [], []
        numbered = list(enumerate(kits, 1))
        # Sheet by sheet, so the small pictures of a large folder are never in memory together.
        for start in range(0, len(numbered), SHEET):
            rows = parallel(one, numbered[start : start + SHEET], pixels=largest(kits))
            names.extend(row[0] for row in rows)
            sheets.append(f"sheet-{len(sheets) + 1:03d}.png")
            sheet = contact_sheet([row[1:] for row in rows], colors, start + 1)
            png.save(sheet, temporary / sheets[-1])
        write_json(temporary / "plates.json", {"sheets": sheets, "plates": names})
        publish(temporary, destination)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
    return {
        "output": str(destination),
        "sheets": [str(destination / name) for name in sheets],
        "plates": [str(destination / name) for name in names],
    }
