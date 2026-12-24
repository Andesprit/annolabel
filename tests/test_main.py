"""CLI entrypoint tests; domain workflows live under tests/core."""

import json
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

import pytest

from annolabel.main import main
from tests.helpers import cli


def test_version_matches_installed_distribution() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "annolabel.main", "--version"],
        text=True,
        capture_output=True,
        check=True,
    )
    assert result.stdout.strip() == f"annolabel {version('annolabel')}"
    assert not result.stderr


def test_submission_accepts_standard_input(source: Path, tmp_path: Path) -> None:
    task = cli("task", source, "-o", tmp_path / "task", "--geometry", "boxes")
    payload = {
        "classifications": [],
        "objects": [{"key": "one", "label": "square", "box": [10, 10, 30, 30]}],
    }
    receipt = cli("submit", task["task"], "--file", "-", stdin=json.dumps(payload))
    assert receipt["status"] == "saved" and receipt["objects"] == 1
    error = cli("submit", receipt["task"], "--file", "-", stdin="{", success=False)
    assert error["code"] == "VALIDATION_ERROR"
    assert cli("task-status", task["task"]) == receipt


def test_missing_task_returns_actionable_io_error(tmp_path: Path) -> None:
    error = cli("task-status", tmp_path / "missing.json", success=False)
    assert error["code"] == "IO_ERROR" and error["recovery"]


def test_folder_index_status_and_submit_recovery(source: Path, tmp_path: Path) -> None:
    folder = tmp_path / "images with spaces"
    folder.mkdir()
    source.rename(folder / source.name)
    initial = cli("task", folder, "-o", tmp_path / "tasks with spaces")
    status = cli("task-status", initial["index"])
    assert status["totals"] == {"images": 1, "saved": 0, "pending": 1}
    payload = json.dumps({"classifications": [], "objects": []})
    error = cli("submit", initial["index"], "--file", "-", stdin=payload, success=False)
    assert error["code"] == "IMAGE_TASK_REQUIRED"
    assert "task-status" in error["recovery"] and status["next_task"] in error["recovery"]
    assert not list(folder.glob("*.labels.json"))
    cli("submit", status["next_task"], "--file", "-", stdin=payload)
    status = cli("task-status", initial["index"])
    assert status["totals"] == {"images": 1, "saved": 1, "pending": 0}
    assert status["tasks"][0]["state"] == "saved"
    error = cli("submit", initial["index"], "--file", "-", stdin=payload, success=False)
    assert error["code"] == "IMAGE_TASK_REQUIRED" and "task-status" in error["recovery"]


@pytest.mark.parametrize(
    "arguments",
    [
        ["info", "missing.png"],
        ["submit", "missing-task.json", "--file", "missing-payload.json"],
        ["label", "IMAGE", "--label", " "],
        ["box", "IMAGE", "--label", "leaf", "--xyxy", "9", "9", "1", "1"],
        ["polygon", "IMAGE", "--label", "leaf", "--points", "[[1,1],[2"],
        ["link", "IMAGE", "--ids", "missing", "other"],
        ["remove", "IMAGE", "--id", "missing"],
        ["render", "IMAGE", "--output", "preview.jpg"],
        ["mask", "IMAGE", "--id", "missing", "--output", "mask.png"],
        ["prepare", "IMAGE", "--output", "OUTPUT", "--categories", "CATEGORIES"],
        ["apply", "IMAGE", "--file", "missing.json", "--output", "OUTPUT"],
        ["review", "IMAGE", "--output", "OUTPUT", "--per-page", "5"],
        ["export", "missing", "--output", "OUTPUT"],
        ["task", "IMAGE", "--output", "OUTPUT", "--instructions", "missing.txt"],
        ["task-status", "CATEGORIES"],
    ],
)
def test_all_command_errors_share_plain_json_contract(
    source: Path, tmp_path: Path, monkeypatch, capsys, arguments: list[str]
) -> None:

    categories = tmp_path / "bad-categories.json"
    categories.write_text("not JSON")
    substitutions = {
        "IMAGE": str(source),
        "OUTPUT": str(tmp_path / "output"),
        "CATEGORIES": str(categories),
    }
    arguments = [substitutions.get(arg, arg) for arg in arguments]
    monkeypatch.setattr(sys, "argv", ["/path/main.py", *arguments])
    with pytest.raises(SystemExit) as caught:
        main()
    assert caught.value.code == 2
    output = capsys.readouterr()
    assert not output.out
    error = json.loads(output.err)
    assert all(error.get(field) for field in ["error", "code", "recovery"])
    assert all(isinstance(detail, str) for detail in error.get("details", []))
    assert not any(
        noise in output.err.lower()
        for noise in [
            "errno",
            "pydantic",
            "value error,",
            "input_value",
            "traceback",
            "errors.pydantic.dev",
        ]
    )
    if arguments[0] == "polygon":
        assert "--points" in output.err and "line 1" in output.err
    if "--categories" in arguments:
        assert str(categories) in error["error"] and "JSON array" in output.err
    if arguments[0] == "task-status":
        assert str(categories) in error["error"] and "task.json" in output.err
    assert not Path(str(source) + ".labels.json").exists()


@pytest.mark.parametrize("command", ["task", "prepare", "review", "export", "render"])
def test_existing_output_names_path_and_keeps_contents(
    source: Path, tmp_path: Path, monkeypatch, capsys, command: str
) -> None:

    if command == "export":
        cli("label", source, "--label", "scene")
    output = tmp_path / ("existing.png" if command == "render" else "existing")
    output.write_bytes(b"keep this existing file")
    monkeypatch.setattr(sys, "argv", ["annolabel", command, str(source), "--output", str(output)])
    with pytest.raises(SystemExit) as caught:
        main()
    assert caught.value.code == 2
    reply = capsys.readouterr()
    assert not reply.out
    error = json.loads(reply.err)
    assert error["code"] == "OUTPUT_EXISTS"
    assert str(output) in error["error"] and "--output" in error["recovery"]
    assert output.read_bytes() == b"keep this existing file"


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        (["task", "photo.jpg"], ["--output", "annolabel task photo.jpg --output"]),
        (["task", "a", "-o", "b", "--geometry", "triangles"], ["triangles", "polygons"]),
        (
            ["box", "a", "--label", "x", "--xyxy", "x", "0", "1", "1"],
            ["invalid float", "--xyxy 50"],
        ),
        (["sumbit"], ["no command 'sumbit'", "annolabel submit"]),
        ([], ["Start here", "annolabel task --help"]),
    ],
)
def test_usage_errors_stay_text_and_show_a_working_command(
    arguments: list[str], expected: list[str]
) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "annolabel.main", *arguments], text=True, capture_output=True
    )
    assert result.returncode == 2 and not result.stdout
    for text in expected:
        assert text in result.stderr


def test_help_and_version_do_not_load_image_libraries() -> None:
    code = (
        "import sys; sys.argv = ['annolabel', '--help']\n"
        "from annolabel.main import main\n"
        "try: main()\nexcept SystemExit: pass\n"
        "assert not {'PIL', 'pydantic'} & set(sys.modules)"
    )
    subprocess.run([sys.executable, "-c", code], check=True, capture_output=True)


def test_text_is_utf8_in_any_locale(source: Path, tmp_path: Path) -> None:
    import os

    payload = tmp_path / "labels.json"
    # Windows editors often add a byte order mark.
    payload.write_bytes(
        b"\xef\xbb\xbf" + '{"classifications":[{"label":"señal 自動車"}],"objects":[]}'.encode()
    )
    environment = {**os.environ, "PYTHONIOENCODING": "ascii", "PYTHONUTF8": "0"}
    task = cli("task", source, "-o", tmp_path / "task")
    result = subprocess.run(
        [sys.executable, "-m", "annolabel.main", "submit", task["task"], "--file", str(payload)],
        env=environment,
        capture_output=True,
        check=True,
    )
    json.loads(result.stdout.decode("utf-8"))
    sidecar = Path(str(source) + ".labels.json").read_bytes().decode("utf-8")
    assert "señal 自動車" in sidecar


def test_people_get_indented_json_and_pipes_get_one_line(source: Path, monkeypatch, capsys) -> None:
    from annolabel import main as entry

    monkeypatch.setattr(sys, "argv", ["annolabel", "info", str(source)])
    entry.main()
    assert capsys.readouterr().out.count("\n") == 1
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True, raising=False)
    entry.main()
    text = capsys.readouterr().out
    assert text.startswith('{\n  "') and json.loads(text)["annotations"] == []


def test_demo_talks_to_a_person_in_a_terminal(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["annolabel", "demo", str(tmp_path / "demo")])
    monkeypatch.setattr("sys.stdout.isatty", lambda: True, raising=False)
    main()
    text = capsys.readouterr().out
    assert "table-2.jpg: Every outline fits the picture better" in text
    assert "Now try:" in text and "{" not in text


def test_long_lists_come_last(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["annolabel", "check", "x"])
    monkeypatch.setattr("annolabel.main._run", lambda args: {"tasks": list(range(99)), "next": "y"})
    main()
    assert capsys.readouterr().out.index("next") < 10


def test_submit_allow_empty_flag_preserves_retry_contract(
    source: Path, tmp_path: Path, monkeypatch, capsys
) -> None:
    from annolabel.core.task import Task, start_task
    from annolabel.main import main

    initial = start_task(str(source), str(tmp_path / "task"), geometry="boxes")
    first = Task(initial["task"]).submit(
        json.dumps(
            {
                "classifications": [],
                "objects": [{"key": "one", "label": "square", "box": [10, 10, 30, 30]}],
            }
        )
    )
    payload = tmp_path / "empty.json"
    payload.write_text('{"classifications": [], "objects": []}')
    args = ["annolabel", "submit", first["task"], "--file", str(payload)]
    monkeypatch.setattr(sys, "argv", args)
    with pytest.raises(SystemExit) as caught:
        main()
    assert caught.value.code == 2
    output = capsys.readouterr()
    assert not output.out
    error = json.loads(output.err)
    assert error["code"] == "OBJECTS_REMOVED"
    assert "one" in error["recovery"] and "--allow-empty" in error["recovery"]
    monkeypatch.setattr(sys, "argv", [*args, "--allow-empty"])
    main()
    output = capsys.readouterr()
    assert not output.err
    saved = json.loads(output.out)
    assert saved["objects"] == 0 and saved["passes_left"] == 0
    monkeypatch.setattr(sys, "argv", args)
    main()
    output = capsys.readouterr()
    assert not output.err and json.loads(output.out) == saved
