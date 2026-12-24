import json
import re
import shutil
from pathlib import Path

import pytest

from annolabel.core.demo import make_demo
from annolabel.core.page import apply_fixes, make_page
from annolabel.modules.validation import InputError
from tests.helpers import cli, save


def page_data(path: Path) -> dict:
    """Read the data that the page's own script reads."""
    html = path.read_text(encoding="utf-8")
    (line,) = re.findall(r"^\s*const DATA\s*=\s*(\{.*\});?$", html, re.M)
    return json.loads(line)


def fixes(data: dict, change) -> dict:
    """Build the file that the page saves after one change per image."""
    images = []
    for item in data["images"]:
        objects = [{k: v for k, v in o.items()} for o in item["objects"]]
        images.append(
            {
                "image": item["path"],
                "image_sha256": item["sha"],
                "base_revision": item["revision"],
                "classifications": item["scenes"],
                "objects": change(objects),
            }
        )
    return {"version": 1, "kind": "annolabel-fixes", "images": images}


@pytest.fixture
def photos(tmp_path: Path, source: Path) -> Path:
    folder = tmp_path / "photos"
    folder.mkdir()
    for name in ["a.png", "b.png"]:
        shutil.copyfile(source, folder / name)
        cli("box", folder / name, "--label", "</script><b>x", "--xyxy", 10, 10, 40, 40)
    return folder


def test_page_works_offline_and_fixes_come_back_once(photos: Path, tmp_path: Path) -> None:
    page = tmp_path / "labels.html"
    result = make_page(str(photos), str(page))
    assert result["images"] == 2 and result["objects"] == 2
    html = page.read_text(encoding="utf-8")
    assert "</script><b>x" not in html and "default-src 'none'" in html
    assert not re.search(r"""(src|href)=["']?https?:""", html)
    data = page_data(page)
    assert data["images"][0]["objects"][0]["label"] == "</script><b>x"

    def rename(objects: list[dict]) -> list[dict]:
        return [{**o, "label": "car"} for o in objects]

    path = save(tmp_path / "fixes.json", fixes(data, rename))
    assert cli("fix", path)["images"] == 2
    assert cli("info", photos / "a.png")["annotations"][0]["label"] == "car"
    again = cli("fix", path)
    assert again["images"] == 0 and again["already_saved"] == 2
    # An older page is replaced; any other file is not.
    make_page(str(photos), str(page))
    other = tmp_path / "other.html"
    other.write_text("mine")
    with pytest.raises(InputError, match="not a review page"):
        make_page(str(photos), str(other))
    assert other.read_text() == "mine"


def test_fixes_without_a_start_never_overwrite_newer_labels(photos: Path, tmp_path: Path) -> None:
    page = tmp_path / "labels.html"
    make_page(str(photos), str(page))
    path = save(tmp_path / "fixes.json", fixes(page_data(page), lambda objects: []))
    cli("label", photos / "b.png", "--label", "new")
    before = (photos / "b.png.labels.json").read_bytes()
    result = apply_fixes(str(path))
    assert result["status"] == "attention" and "b.png" in result["not_saved"][0]
    assert result["images"] == 1 and cli("info", photos / "a.png")["annotations"] == []
    assert (photos / "b.png.labels.json").read_bytes() == before
    # Alone, the picture that cannot be saved is an error.
    data = json.loads(path.read_text())
    path.write_text(json.dumps({**data, "images": data["images"][1:]}))
    with pytest.raises(InputError) as error:
        apply_fixes(str(path))
    assert error.value.code == "FIXES_NOT_APPLIED"


def test_fixes_join_labels_that_changed_after_the_page(photos: Path, tmp_path: Path) -> None:
    page = tmp_path / "labels.html"
    make_page(str(photos), str(page))
    data = fixes(page_data(page), lambda objects: [{**o, "label": "car"} for o in objects])
    for image in data["images"]:
        objects = [{**o, "label": "</script><b>x"} for o in image["objects"]]
        image["start"] = json.dumps({"classifications": [], "objects": objects})
    cli("label", photos / "b.png", "--label", "outdoor, night")
    cli("box", photos / "b.png", "--label", "dog", "--xyxy", 50, 50, 60, 60)
    assert apply_fixes(str(save(tmp_path / "fixes.json", data)))["images"] == 2
    assert [a["label"] for a in cli("info", photos / "b.png")["annotations"]] == [
        "outdoor, night",
        "car",
        "dog",
    ]


def test_an_agent_cannot_undo_what_a_person_checked(photos: Path, tmp_path: Path) -> None:
    page = tmp_path / "labels.html"
    make_page(str(photos), str(page))
    data = fixes(page_data(page), lambda objects: [{**o, "label": "car"} for o in objects])
    cli("fix", save(tmp_path / "fixes.json", data))
    task = cli("task", photos, "-o", tmp_path / "again", "--geometry", "boxes")
    assert task["checked_by_a_person"] == 2 and "keep them" in task["next"]
    empty = {"classifications": [], "objects": []}
    new = {"key": "n", "label": "dog", "box": [50, 50, 60, 60]}
    payload = save(tmp_path / "s.json", {"images": {"a.png": {**empty, "objects": [new]}}})
    error = cli("submit", task["index"], "--file", payload, success=False)
    assert "checked by a person" in error["details"][0] and "--replace-checked" in error["recovery"]
    one = save(tmp_path / "one.json", {**empty, "objects": [new]})
    error = cli("submit", task["tasks"][0]["task"], "--file", one, success=False)
    assert error["code"] == "CHECKED_BY_A_PERSON"
    assert cli("info", photos / "a.png")["annotations"][0]["label"] == "car"
    # New objects beside the corrected one are welcome.
    saved = json.loads(Path(task["submission"]).read_text())["images"]["a.png"]
    saved["objects"].append(new)
    cli("submit", task["index"], "--file", save(payload, {"images": {"a.png": saved}}))
    assert len(cli("info", photos / "a.png")["annotations"]) == 2
    cli("submit", task["tasks"][1]["task"], "--file", one, "--replace-checked")
    assert cli("info", photos / "b.png")["annotations"][0]["label"] == "dog"


def test_estimate_goes_on_until_unchecked_labels_change(photos: Path, tmp_path: Path) -> None:
    page = tmp_path / "labels.html"
    make_page(str(photos), str(page))
    data = fixes(page_data(page), lambda objects: objects)
    data["images"][0]["right"] = [data["images"][0]["objects"][0]["key"]]
    data["images"].pop()
    data |= {"source": str(photos), "sample": {"looked": 1, "wrong": 0}}
    result = cli("fix", save(tmp_path / "fixes.json", data))
    assert result["images"] == 0 and result["already_saved"] == 1
    assert make_page(str(photos), str(page))["checked"] == 1
    data = page_data(page)
    assert data["sample"] == {"looked": 1, "wrong": 0} and len(data["images"][0]["checked"]) == 1
    cli("box", photos / "b.png", "--label", "dog", "--xyxy", 50, 50, 60, 60)
    make_page(str(photos), str(page))
    assert page_data(page)["sample"] == {"looked": 0, "wrong": 0}


def test_wrong_fixes_file_is_explained(tmp_path: Path) -> None:
    error = cli("fix", save(tmp_path / "x.json", {"a": 1}), success=False)
    assert "annolabel-fixes" in error["recovery"]


def test_demo_finds_its_mistakes_and_a_person_can_fix_them(tmp_path: Path) -> None:
    result = make_demo(str(tmp_path / "demo"))
    found = {(Path(f["image"]).name, f["code"]) for f in result["findings"]}
    assert found == {
        ("table-2.jpg", "MEASURED_ON_A_SMALLER_COPY"),
        ("table-3.jpg", "DUPLICATE"),
        ("table-3.jpg", "SIMILAR_LABEL"),
    }
    assert Path(result["plate"]).is_file() and Path(result["page"]).is_file()
    with pytest.raises(InputError, match="already exists"):
        make_demo(str(tmp_path / "demo"))


def test_check_and_plates_for_a_folder(photos: Path, tmp_path: Path) -> None:
    report = cli("check", photos)
    assert report["images"] == 2 and report["findings"] == []
    result = cli("plate", photos, "-o", tmp_path / "plates")
    assert len(result["plates"]) == 2 and len(result["sheets"]) == 1
    assert all(Path(p).is_file() for p in result["plates"] + result["sheets"])
    single = tmp_path / "one.png"
    cli("plate", photos / "a.png", "-o", single, "--title", "Hello")
    cli("plate", photos / "a.png", "-o", single, success=False)
    cli("plate", photos / "a.png", "-o", single, "--force")


def test_check_does_not_call_an_unlabeled_image_clean(source: Path) -> None:
    error = cli("check", source, success=False)
    assert error["code"] == "NO_ANNOTATIONS" and "annolabel task" in error["recovery"]


def test_open_lines_pass_checks_pages_fixes_and_every_export(photos: Path, tmp_path: Path) -> None:
    flat = {"key": "level", "label": "level", "line": [[10, 30], [30, 30], [50, 30]]}
    upright = {"key": "edge", "label": "level", "line": [[70, 10], [70, 60]]}
    for name in ("a.png", "b.png"):
        task = cli("task", photos / name, "-o", tmp_path / name, "--geometry", "lines")
        labels = {"classifications": [], "objects": [flat, upright]}
        cli(
            "submit", task["task"], "--file", save(tmp_path / "lines.json", labels), "--allow-empty"
        )
    cli("check", photos)
    cli("plate", photos, "-o", tmp_path / "plates")
    cli("review", photos / "a.png", "-o", tmp_path / "review")
    page = tmp_path / "labels.html"
    cli("page", photos, "-o", page)

    def change(objects: list[dict]) -> list[dict]:
        return [{**o, "label": "water"} for o in objects if o["key"] == "level"]

    data = fixes(page_data(page), change)
    assert cli("fix", save(tmp_path / "fixes.json", data))["images"] == 2
    saved = json.loads((photos / "a.png.labels.json").read_text())["annotations"]
    assert [(a["kind"], a["label"]) for a in saved] == [("line", "water")]
    task = cli("task", photos / "a.png", "-o", tmp_path / "again", "--geometry", "lines")
    back = {"classifications": [], "objects": [{**flat, "label": "water"}, upright]}
    error = cli("submit", task["task"], "--file", save(tmp_path / "x.json", back), success=False)
    assert error["code"] == "CHECKED_BY_A_PERSON"
    for name in ("yolo", "yolo-seg", "voc", "masks"):
        result = cli("export", photos, "-o", tmp_path / name, "--format", name)
        assert result["objects"] == 0 and "2 lines" in result["warnings"][-1]
