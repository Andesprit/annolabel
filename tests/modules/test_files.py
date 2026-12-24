import os
import stat
from pathlib import Path

import pytest

from annolabel.modules.files import decode, quote, shown
from tests.helpers import cli


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16"])
def test_text_written_by_any_editor_is_read(encoding: str) -> None:
    assert decode("Blätter, 叶子".encode(encoding)) == "Blätter, 叶子"


def test_text_an_older_version_wrote_on_windows_is_read(monkeypatch) -> None:
    monkeypatch.setattr("locale.getpreferredencoding", lambda _: "cp1252")
    assert decode("Blätter".encode("cp1252")) == "Blätter"
    with pytest.raises(UnicodeDecodeError):
        decode(b"\x81")


def test_windows_paths_can_be_copied_and_run(monkeypatch) -> None:
    path = r"C:\Users\Ana\my photos"
    assert shown(path) == rf"'{path}'"
    monkeypatch.setattr("annolabel.modules.files.os.name", "nt")
    windows = quote(path)
    monkeypatch.undo()
    assert windows == f'"{path}"'


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_saved_labels_have_normal_permissions(source: Path) -> None:
    cli("label", source, "--label", "scene")
    sidecar = Path(str(source) + ".labels.json")
    plain = source.with_name("plain.txt")
    plain.write_text("")
    assert stat.S_IMODE(sidecar.stat().st_mode) == stat.S_IMODE(plain.stat().st_mode)
    sidecar.chmod(0o640)
    cli("label", source, "--label", "other")
    assert stat.S_IMODE(sidecar.stat().st_mode) == 0o640
