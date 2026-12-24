"""Bundle staging cleans up after filesystem failures."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from PIL import Image

from annolabel.modules import views
from annolabel.modules.views import write_bundle
from annolabel.schemas.annotations import Document
from annolabel.schemas.workflow import Rules


def test_failed_publish_removes_staged_views(document: Document, tmp_path: Path) -> None:
    output = tmp_path / "views"
    with patch("annolabel.modules.views.os.rename", side_effect=OSError("publish failed")):
        with pytest.raises(OSError, match="publish failed"):
            write_bundle(
                Image.new("RGB", (100, 80)), document, str(output), rules=Rules(), short=True
            )
    assert not output.exists()
    assert not list(tmp_path.glob(".annolabel-views-*"))


def test_short_bundle_omits_unused_panels_and_says_so(document: Document, tmp_path: Path) -> None:
    image = Image.new("RGB", (100, 80), "white")
    short = write_bundle(
        image, document, str(tmp_path / "short"), rules=Rules(), prepare=True, short=True
    )
    assert short["overview"] is None and short["grid"] is None and short["review_pages"] == []
    assert sorted(p.name for p in (tmp_path / "short").glob("*.png")) == [
        "original.png",
        "view.png",
    ]
    detailed = write_bundle(
        image, document, str(tmp_path / "detailed"), rules=Rules(), prepare=True
    )
    assert Path(detailed["overview"]).exists() and Path(detailed["grid"]).exists()
    for bundle in [short, detailed]:
        views = json.loads(Path(bundle["packet"]).read_text())["views"]
        assert all(Path(v["path"]).exists() for v in views)


def test_ruler_numbers_never_overlap(monkeypatch):
    drawn = []
    monkeypatch.setattr(views, "write", lambda draw, xy, text, *rest: drawn.append((xy, text)))
    for width, low, high in [(384, 660, 893), (1000, 0, 12500), (300, 5, 65), (76, 0, 9999)]:
        drawn.clear()
        views._ruler(Image.new("RGB", (width, 30)), (low, 0, high, 30), "")
        row = sorted((x, text) for (x, y), text in drawn if y == 27)
        assert row[0][1] == str(low) and row[-1][1] == str(high)
        for (x, text), (after, _) in zip(row, row[1:]):
            assert x + views._font(12).getlength(text) <= after
