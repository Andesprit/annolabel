"""Pascal VOC detection files."""

import math
from pathlib import Path
from typing import TYPE_CHECKING
from xml.etree import ElementTree

from annolabel.modules.files import write_text

if TYPE_CHECKING:
    from annolabel.modules.dataset import Record

README = (
    "Pascal VOC detection: Annotations/*.xml, JPEGImages/ and ImageSets/Main/*.txt.\n"
    "Boxes are whole pixels counted from 1, as in the VOC devkit. Polygons are not part of VOC.\n"
)


def write(root: Path, records: list["Record"], category_ids: dict[str, int]) -> str:
    """Write one XML file per image and the split lists."""
    folder = root / "Annotations"
    folder.mkdir()
    for record in records:
        info = record.document.image
        page = ElementTree.Element("annotation")

        def add(parent: ElementTree.Element, name: str, value: object) -> None:
            ElementTree.SubElement(parent, name).text = str(value)

        add(page, "folder", "JPEGImages")
        add(page, "filename", record.name)
        size = ElementTree.SubElement(page, "size")
        for name, value in [("width", info.width), ("height", info.height), ("depth", 3)]:
            add(size, name, value)
        add(page, "segmented", 0)
        for figure in record.figures:
            item = ElementTree.SubElement(page, "object")
            for name, value in [
                ("name", figure.label),
                ("pose", "Unspecified"),
                ("truncated", 0),
                ("difficult", 0),
            ]:
                add(item, name, value)
            box = ElementTree.SubElement(item, "bndbox")
            x1, y1, x2, y2 = figure.box
            add(box, "xmin", math.floor(x1) + 1)
            add(box, "ymin", math.floor(y1) + 1)
            add(box, "xmax", math.ceil(x2))
            add(box, "ymax", math.ceil(y2))
        ElementTree.indent(page)
        text = ElementTree.tostring(page, encoding="unicode") + "\n"
        write_text(folder / f"{record.stem}.xml", text)
    lists = root / "ImageSets/Main"
    lists.mkdir(parents=True)
    for name in ("train", "val"):
        stems = [r.stem for r in records if r.split == name]
        if stems:
            write_text(lists / f"{name}.txt", "\n".join(stems) + "\n")
    write_text(lists / "trainval.txt", "\n".join(r.stem for r in records) + "\n")
    write_text(root / "labels.txt", "".join(f"{name}\n" for name in category_ids))
    return "Annotations"
