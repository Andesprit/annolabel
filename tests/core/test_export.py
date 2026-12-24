"""Object identity, compatibility, and portable COCO dataset integration checks."""

import csv
import json
from pathlib import Path
from unittest.mock import create_autospec

import pytest
from PIL import Image
from pycocotools.coco import COCO

from annolabel.core.export import export_dataset
from annolabel.services.images.base import ImageServiceBase
from annolabel.services.images.local import LocalImageService
from tests.helpers import cli


def source_at(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (100, 80), "white").save(path)
    return path


def read_coco(root: Path) -> dict:
    return json.loads((root / "annotations/instances_default.json").read_text())


def test_linked_object_exports_once_and_classification_is_separate(tmp_path: Path) -> None:
    source = source_at(tmp_path / "photo.png")
    box = cli("box", source, "--label", "triangle", "--xyxy", 10, 10, 50, 50)["annotation"]
    polygon = cli(
        "polygon",
        source,
        "--label",
        "triangle",
        "--points",
        "[[10,10],[50,10],[30,50]]",
        "--object-id",
        box["object_id"],
    )["annotation"]
    assert polygon["object_id"] == box["object_id"]
    cli("label", source, "--label", "indoor", "--note", "scene classification")
    output = tmp_path / "dataset"
    result = cli("export", source, "--output", output)
    assert result["format"] == "coco" and result["objects"] == 1 and result["classifications"] == 1
    assert "warnings" not in result
    coco = read_coco(output)
    assert coco["categories"] == [{"id": 1, "name": "triangle", "supercategory": ""}]
    assert coco["annotations"] == [
        {
            "id": 1,
            "image_id": 1,
            "category_id": 1,
            "bbox": [10, 10, 40, 40],
            "area": 800,
            "iscrowd": 0,
            "segmentation": [[10, 10, 50, 10, 30, 50]],
        }
    ]
    with (output / "classifications.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert rows[0]["label"] == "indoor"
    assert (output / rows[0]["file_name"]).exists()
    provenance = json.loads((output / "provenance.json").read_text())
    assert provenance["objects"][0]["object_id"] == box["object_id"]
    assert len(provenance["objects"][0]["source_annotations"]) == 2
    reference = COCO(str(output / "annotations/instances_default.json"))
    assert reference.getAnnIds() == [1]
    mask = reference.annToMask(reference.loadAnns([1])[0])
    assert mask.shape == (80, 100)
    assert mask[20, 30] == 1 and mask[70, 90] == 0
    cli("export", source, "--output", output, success=False)
    assert read_coco(output) == coco


def test_link_existing_shapes_and_preserve_identity_on_edits(tmp_path: Path) -> None:
    source = source_at(tmp_path / "photo.png")
    box = cli("box", source, "--label", "leaf", "--xyxy", 0, 0, 60, 60)["annotation"]
    polygon = cli("polygon", source, "--label", "leaf", "--points", "[[10,10],[50,10],[30,50]]")[
        "annotation"
    ]
    assert polygon["object_id"] != box["object_id"]
    cli("link", source, "--ids", box["id"], polygon["id"])
    changed = cli("box", source, "--id", box["id"], "--label", "petal", "--xyxy", 5, 5, 55, 55)[
        "annotation"
    ]
    assert changed["object_id"] == box["object_id"]
    annotations = cli("info", source)["annotations"]
    assert {a["label"] for a in annotations} == {"petal"}
    cli("remove", source, "--id", box["id"])
    output = tmp_path / "dataset"
    cli("export", source, "-o", output)
    # Polygon-only objects derive a box, retaining the object identity.
    assert read_coco(output)["annotations"][0]["bbox"] == [10, 10, 40, 40]
    assert cli("info", source)["annotations"][0]["object_id"] == box["object_id"]


def test_same_label_objects_are_not_merged_and_v1_is_readable(tmp_path: Path) -> None:
    source = source_at(tmp_path / "photo.png")
    cli("box", source, "--label", "car", "--xyxy", 1, 1, 10, 10)
    cli("box", source, "--label", "car", "--xyxy", 20, 20, 40, 40)
    sidecar = source.with_name(source.name + ".labels.json")
    data = json.loads(sidecar.read_text())
    data["version"] = 1
    for annotation in data["annotations"]:
        annotation.pop("object_id")
    sidecar.write_text(json.dumps(data))
    original = sidecar.read_bytes()
    output = tmp_path / "dataset"
    result = cli("export", source, "-o", output)
    assert result["objects"] == 2
    assert sidecar.read_bytes() == original
    assert all("segmentation" not in a for a in read_coco(output)["annotations"])
    assert cli("info", source)["version"] == 2


def test_invalid_links_do_not_modify_sidecar(tmp_path: Path) -> None:
    source = source_at(tmp_path / "photo.png")
    a = cli("box", source, "--label", "a", "--xyxy", 0, 0, 20, 20)["annotation"]
    b = cli("box", source, "--label", "a", "--xyxy", 0, 0, 30, 30)["annotation"]
    c = cli("polygon", source, "--label", "b", "--points", "[[0,0],[20,0],[10,20]]")["annotation"]
    d = cli("polygon", source, "--label", "a", "--points", "[[0,0],[40,0],[10,40]]")["annotation"]
    label = cli("label", source, "--label", "scene")["annotation"]
    sidecar = Path(cli("info", source)["sidecar"])
    original = sidecar.read_bytes()
    for other in [b["id"], c["id"], d["id"], label["id"], "unknown", a["id"]]:
        cli("link", source, "--ids", a["id"], other, success=False)
        assert sidecar.read_bytes() == original
    cli(
        "polygon",
        source,
        "--label",
        "a",
        "--points",
        "[[0,0],[20,0],[10,20]]",
        "--object-id",
        "missing",
        success=False,
    )
    assert sidecar.read_bytes() == original


def test_folder_export_handles_duplicate_names_exif_and_shared_vocabulary(tmp_path: Path) -> None:
    images = tmp_path / "inputs"
    a = source_at(images / "a/photo.jpg")
    b = source_at(images / "b/photo.jpg")
    exif = Image.Exif()
    exif[274] = 6
    Image.new("RGB", (100, 80), "red").save(b, exif=exif)
    cli("box", a, "--label", "zebra", "--xyxy", 0, 0, 100, 80)
    cli("box", b, "--label", "ant", "--xyxy", 0, 0, 80, 100)
    output = tmp_path / "dataset"
    cli("export", images, "-o", output)
    coco = read_coco(output)
    assert [c["name"] for c in coco["categories"]] == ["ant", "zebra"]
    assert len({i["file_name"] for i in coco["images"]}) == 2
    for record in coco["images"]:
        with Image.open(output / "images/default" / record["file_name"]) as image:
            assert image.size == (record["width"], record["height"])
            assert image.getexif().get(274) is None
    subset = tmp_path / "subset"
    cli("export", a, "-o", subset, "--categories", output / "categories.json")
    assert read_coco(subset)["annotations"][0]["category_id"] == 2
    assert read_coco(subset)["categories"] == coco["categories"]


@pytest.mark.parametrize("vocabulary", [["missing"], ["car", "car"], [1], "car", {"car": 1}, None])
def test_bad_vocabulary_leaves_no_partial_export(tmp_path: Path, vocabulary: object) -> None:
    source = source_at(tmp_path / "photo.png")
    cli("box", source, "--label", "car", "--xyxy", 0, 0, 10, 10)
    vocab = tmp_path / "categories.json"
    vocab.write_text(json.dumps(vocabulary))
    output = tmp_path / "dataset"
    cli("export", source, "-o", output, "--categories", vocab, success=False)
    assert not output.exists()


def test_image_without_labels_exports_as_empty_with_warning(tmp_path: Path) -> None:
    source = source_at(tmp_path / "unlabeled image.png")
    output = tmp_path / "dataset"
    result = cli("export", source, "-o", output)
    assert result["images"] == 1 and result["objects"] == 0
    assert str(source) in result["warnings"][0]
    assert not Path(str(source) + ".labels.json").exists()


@pytest.mark.parametrize("folder", [False, True])
@pytest.mark.parametrize("classifications", [[], [{"label": "empty scene"}]])
def test_zero_object_sidecar_exports_with_warning(
    tmp_path: Path, folder: bool, classifications: list[dict]
) -> None:
    source = source_at(tmp_path / "photo.png")
    task = cli("task", source, "-o", tmp_path / "task")
    cli(
        "submit",
        task["task"],
        "--file",
        "-",
        stdin=json.dumps({"classifications": classifications, "objects": []}),
    )
    sidecar = Path(str(source) + ".labels.json")
    before = sidecar.read_bytes()
    output = tmp_path / "empty"
    result = cli("export", tmp_path if folder else source, "-o", output)
    assert result["objects"] == 0 and result["classifications"] == len(classifications)
    assert str(source) in result["warnings"][0]
    assert "zero objects" in result["warnings"][0]
    assert sidecar.read_bytes() == before
    assert len(read_coco(output)["images"]) == 1
    assert read_coco(output)["annotations"] == []


def test_stale_source_is_not_exported(tmp_path: Path) -> None:
    source = source_at(tmp_path / "photo.png")
    cli("box", source, "--label", "car", "--xyxy", 0, 0, 10, 10)
    Image.new("RGB", (100, 80), "black").save(source)
    cli("export", source, "-o", tmp_path / "stale", success=False)
    assert not (tmp_path / "stale").exists()


def test_injected_reader_failure_during_export_leaves_no_dataset(
    source: Path, tmp_path: Path
) -> None:
    # A gray picture is always decoded, because its file is not RGB.
    Image.new("L", (100, 80)).save(source)
    cli("label", source, "--label", "scene")
    service = create_autospec(ImageServiceBase, instance=True)
    service.identify.return_value = LocalImageService().identify(source)
    service.load.side_effect = OSError("source became unavailable")
    output = tmp_path / "dataset"
    with pytest.raises(OSError, match="source became unavailable"):
        export_dataset(str(source), str(output), image_service=service)
    assert not output.exists()
    assert not list(tmp_path.glob(".annolabel-export-*"))


def labeled_folder(root: Path) -> Path:
    """Write four images with a box-only and a polygon object; one is a rotated phone photo."""
    folder = root / "photos"
    for index in range(4):
        path = folder / f"p{index}.jpg"
        path.parent.mkdir(exist_ok=True)
        exif = Image.Exif()
        if index == 0:
            exif[274] = 6
        Image.new("RGB", (100, 80), (index * 40, 90, 120)).save(path, exif=exif)
        cli("box", path, "--label", "car", "--xyxy", 10, 20, 50, 60)
        cli("polygon", path, "--label", 'äpple: "x"', "--points", "[[0,0],[40,0],[0,40]]")
    return folder


def test_yolo_export_values_split_and_original_files(tmp_path: Path) -> None:
    folder = labeled_folder(tmp_path)
    output = tmp_path / "yolo"
    result = cli("export", folder, "-o", output, "--format", "yolo", "--val", 0.25)
    assert result["splits"] == {"train": 3, "val": 1} and "warnings" not in result
    images = sorted(p for p in output.rglob("images/*/*"))
    labels = sorted(p for p in output.rglob("labels/*/*"))
    assert [p.stem for p in images] == [p.stem for p in labels] and len(images) == 4
    provenance = json.loads((output / "provenance.json").read_text())
    for row in provenance["images"]:
        exported = output / row["exported_file"]
        if Path(row["source"]).name == "p0.jpg":
            # Only the rotated photo needs a new file; its numbers use the upright size.
            assert exported.suffix == ".png"
            text = next(p for p in labels if p.stem == exported.stem).read_text()
            assert text.splitlines()[0] == "0 0.375000 0.400000 0.500000 0.400000"
        else:
            with Image.open(exported) as copy, Image.open(row["source"]) as source:
                assert copy.tobytes() == source.tobytes() and not copy.getexif()
    data = (output / "data.yaml").read_text(encoding="utf-8")
    assert "val: images/val" in data and '  1: "äpple: \\"x\\""' in data
    again = tmp_path / "again"
    cli("export", folder, "-o", again, "--format", "yolo", "--val", 0.25)
    assert {p.name for p in again.rglob("images/val/*")} == {
        p.name for p in output.rglob("images/val/*")
    }


def test_yolo_polygons_masks_and_voc(tmp_path: Path) -> None:
    from xml.etree import ElementTree

    source = labeled_folder(tmp_path) / "p1.jpg"
    result = cli("export", source, "-o", tmp_path / "seg", "--format", "yolo-seg")
    assert "1 object has only a box" in result["warnings"][0]
    lines = (tmp_path / "seg/labels/train/000001.txt").read_text().splitlines()
    assert lines[0].split()[1:3] == ["0.100000", "0.250000"] and len(lines[0].split()) == 9
    assert lines[1] == "1 0.000000 0.000000 0.400000 0.000000 0.000000 0.500000"
    cli("export", source, "-o", tmp_path / "masks", "--format", "masks")
    with Image.open(tmp_path / "masks/masks/classes/default/000001.png") as mask:
        assert mask.size == (100, 80)
        assert [mask.getpixel(p) for p in [(5, 5), (45, 55), (49, 59), (50, 60)]] == [2, 1, 1, 0]
    with Image.open(tmp_path / "masks/masks/objects/default/000001.png") as mask:
        assert [mask.getpixel(p) for p in [(5, 5), (45, 55), (90, 70)]] == [2, 1, 0]
    cli("export", source, "-o", tmp_path / "voc", "--format", "voc")
    page = ElementTree.parse(tmp_path / "voc/Annotations/000001.xml")
    box = page.find("object/bndbox")
    assert [int(box.find(n).text) for n in ["xmin", "ymin", "xmax", "ymax"]] == [11, 21, 50, 60]
    assert page.findall("object/name")[1].text == 'äpple: "x"'


def test_coco_split_keeps_ids_unique_and_bad_share_fails(tmp_path: Path) -> None:
    folder = labeled_folder(tmp_path)
    output = tmp_path / "split"
    cli("export", folder, "-o", output, "--val", 0.5, "--images", "original")
    train = COCO(str(output / "annotations/instances_train.json"))
    val = COCO(str(output / "annotations/instances_val.json"))
    assert len(train.imgs) == len(val.imgs) == 2 and not set(train.anns) & set(val.anns)
    assert train.cats == val.cats and train.dataset["info"]
    for name, data in [("train", train), ("val", val)]:
        for image in data.imgs.values():
            with Image.open(output / "images" / name / image["file_name"]) as picture:
                assert picture.size == (image["width"], image["height"])
    for share in [0, 1, 2]:
        cli("export", folder, "-o", tmp_path / "bad", "--val", share, success=False)
    assert not (tmp_path / "bad").exists()


def test_labels_without_their_image_are_named(tmp_path: Path) -> None:
    folder = labeled_folder(tmp_path)
    (folder / "p2.jpg").unlink()
    error = cli("export", folder, "-o", tmp_path / "out", success=False)
    assert error["code"] == "IMAGE_MISSING" and "p2.jpg.labels.json" in error["error"]


def test_labelstudio_export_points_at_sources_with_percent_geometry(tmp_path: Path) -> None:
    source = source_at(tmp_path / "data/photo.png")
    cli("box", source, "--label", "cap", "--xyxy", 10, 20, 50, 60)
    task = cli("task", source, "-o", tmp_path / "task", "--geometry", "boxes")
    payload = json.loads((Path(task["task"]).parent / "annotations.json").read_text())
    payload["objects"].append(
        {"key": "v1", "label": "level", "line": [[10, 40], [50, 40], [90, 44]]}
    )
    cli(
        "submit",
        task["task"],
        "--file",
        "-",
        stdin=json.dumps({"classifications": [], "objects": payload["objects"]}),
    )
    result = cli(
        "export",
        source,
        "-o",
        tmp_path / "ls",
        "--format",
        "labelstudio",
        "--document-root",
        tmp_path,
    )
    assert result["format"] == "labelstudio" and result["images"] == 1
    tasks = json.loads(Path(result["tasks"]).read_text())
    assert tasks[0]["data"]["image"] == "/data/local-files/?d=data/photo.png"
    results = {r["type"]: r for r in tasks[0]["predictions"][0]["result"]}
    assert results["rectanglelabels"]["value"] == {
        "x": 10,
        "y": 25,
        "width": 40,
        "height": 50,
        "rotation": 0,
        "rectanglelabels": ["cap"],
    }
    line = results["vectorlabels"]["value"]
    assert [(v["x"], v["y"]) for v in line["vertices"]] == [(10, 50), (50, 50), (90, 55)]
    assert line["closed"] is False and line["vectorlabels"] == ["level"]
    config = Path(result["config"]).read_text()
    assert '<Label value="level" background="#f0a500"/>' in config and 'name="line"' in config
    outside = cli(
        "export",
        source,
        "-o",
        tmp_path / "ls2",
        "--format",
        "labelstudio",
        "--document-root",
        tmp_path / "elsewhere",
        success=False,
    )
    assert "document root" in outside["error"]
