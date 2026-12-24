"""Deterministic image packets and paginated reviews; no boundary inference."""

import json
import math
import os
import shutil
import tempfile
import textwrap
from collections.abc import Callable
from functools import lru_cache, partial
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from pydantic import BaseModel

from annolabel.modules import png
from annolabel.modules.batch import snapshot
from annolabel.modules.files import publish, shown, write_json, write_text
from annolabel.modules.parallel import parallel
from annolabel.modules.plate import (
    Figure,
    draw_figures,
    figures,
    font,
    label_colors,
    text_font,
    write,
)
from annolabel.modules.validation import InputError
from annolabel.schemas.annotations import Document
from annolabel.schemas.task import Submission
from annolabel.schemas.workflow import Batch, Packet, Region, Rules, View

MARGIN_X, MARGIN_Y = 58, 50
GROUND = "#101827"


@lru_cache
def _schema(model: type[BaseModel]) -> dict:
    return model.model_json_schema()


def _font(size: int = 15) -> ImageFont.FreeTypeFont:
    return font(size, "text")


def link_or_copy(source: Path, target: Path) -> None:
    """Reuse identical bytes without encoding or storing them twice."""
    try:
        os.link(source, target)
    except OSError:
        shutil.copyfile(source, target)


def _ruler(image: Image.Image, rect: tuple, title: str, grid: bool = False) -> Image.Image:
    """Add original-pixel rulers outside the content; never obscure it with labels."""
    canvas = Image.new("RGB", (image.width + MARGIN_X, image.height + MARGIN_Y), GROUND)
    canvas.paste(image, (MARGIN_X, MARGIN_Y))
    draw = ImageDraw.Draw(canvas)
    write(draw, (5, 3), title, _font(14), "white")
    x1, y1, x2, y2 = rect
    for axis in (0, 1):
        low, high = (x1, x2) if axis == 0 else (y1, y2)
        length = image.width if axis == 0 else image.height
        step = max(1, math.ceil((high - low) / max(1, length // 90)))
        ticks = (
            [low]
            + list(range(math.ceil(low / step) * step, math.floor(high / step) * step + 1, step))
            + [high]
        )
        positions = []
        for value in sorted(set(ticks)):
            pos = round((value - low) * length / (high - low))
            # Avoid crowded labels; the last one on top is moved left to fit, so it needs more room.
            room = 76 if axis == 0 else 42
            crowds_last = value != high and pos and length - pos < room
            if crowds_last or (positions and pos - positions[-1] < (42 if value != high else room)):
                continue
            positions.append(pos)
            label = f"{value:g}"
            if axis == 0:
                x = MARGIN_X + min(pos, image.width - 1)
                write(
                    draw,
                    (max(MARGIN_X, min(x - 10, canvas.width - 40)), 27),
                    label,
                    _font(12),
                    "white",
                )
                if grid:
                    draw.line((x, MARGIN_Y, x, canvas.height - 1), fill="#9ca3af", width=1)
            else:
                y = MARGIN_Y + min(pos, image.height - 1)
                write(draw, (2, min(y - 6, canvas.height - 16)), label, _font(12), "white")
                if grid:
                    draw.line((MARGIN_X, y, canvas.width - 1, y), fill="#9ca3af", width=1)
    return canvas


def _legend(items: list[Figure], colors: dict[str, str], width: int) -> Image.Image:
    """List every numbered figure below an overview."""
    size, pad = 15, 10
    lines = [
        (item, i == 0, line)
        for item in items
        for i, line in enumerate(
            textwrap.wrap(f"{item.key}: {item.label}", max(30, (width - 70) // 8)) or [item.key]
        )
    ]
    legend = Image.new("RGB", (width, max(30, len(lines) * 22 + 12)), GROUND)
    draw = ImageDraw.Draw(legend)
    for row, (item, first, line) in enumerate(lines):
        y = 6 + row * 22
        if first:
            draw.rectangle((pad, y, pad + 38, y + 18), fill=colors[item.label])
            write(draw, (pad + 19, y + 9), str(item.number), font(14), GROUND, "mm")
        face = text_font(line, size, "text")
        if face:
            write(draw, (pad + 48, y + 9), line, face, "white", "lm")
    return legend


def _region_crop(key: str, box: tuple, size: tuple[int, int], padding: float) -> tuple:
    x1, y1, x2, y2 = box
    if not (0 <= x1 < x2 <= size[0] and 0 <= y1 < y2 <= size[1]):
        raise ValueError(f"region {key}: box must be ordered and inside the source image")
    px, py = max(16, (x2 - x1) * padding), max(16, (y2 - y1) * padding)
    return (
        max(0, math.floor(x1 - px)),
        max(0, math.floor(y1 - py)),
        min(size[0], math.ceil(x2 + px)),
        min(size[1], math.ceil(y2 + py)),
    )


def _roomy(item: Figure, size: tuple[int, int]) -> tuple[float, float, float, float]:
    """Give a flat line a box with some height and width, so it can be cropped."""
    x1, y1, x2, y2 = item.box
    if not item.open:
        return item.box
    return max(0, x1 - 1), max(0, y1 - 1), min(size[0], x2 + 1), min(size[1], y2 + 1)


def short_guide(rules: Rules, size: tuple[int, int] | None = None) -> str:
    """Tell an agent what to label and how to write it down.

    :param rules: Researcher instructions and requirements.
    :param size: Size of the one image; None writes the guide of a whole folder.
    :returns: Plain text.
    """
    if rules.categories is None:
        labels = "any label (unrestricted)"
    elif not rules.categories:
        labels = "none; this task allows no objects"
    else:
        labels = "only " + json.dumps(rules.categories, ensure_ascii=False)
    name = rules.categories[0] if rules.categories else "leaf"
    shape = {
        "boxes": '"box": [120, 80, 310, 240]',
        "lines": '"line": [[120, 160], [200, 158], [310, 162]]',
    }.get(rules.geometry, '"polygon": [[120, 160], [200, 80], [310, 150], [210, 240]]')
    entry = (
        f'{{"key": "obj1", "label": {json.dumps(name, ensure_ascii=False)}, {shape}, "note": null}}'
    )
    snapshot_ = f'{{"classifications": [{{"label": "outdoor"}}], "objects": [{entry}]}}'
    if size:
        view = f"Open view.png: {size[0]} x {size[1]} EXIF-oriented source pixels, with no padding, grid or resizing."
        example = snapshot_
        how = (
            "Edit submission.json, then submit it: annolabel submit task.json --file submission.json\n"
            "submission.json starts as the saved state of this checkpoint, in submit format (schema.json).\n"
        )
        again = "with the new task handle. If a response is lost, use task-status on the initial handle."
    else:
        view = (
            "Open the view of every task. A view has the exact EXIF-oriented pixels of its image, with no\n"
            "padding, grid or resizing. The reply and tasks.json give its width and height."
        )
        example = f'{{"images": {{"photo.jpg": {snapshot_}}}}}'
        how = (
            "Edit the submission.json next to this file; it has one entry per image. Then save all images\n"
            "at once: annolabel submit tasks.json --file submission.json. The submission.json files inside\n"
            "the numbered folders are only for working on one image at a time; leave them alone here.\n"
        )
        again = (
            "in a file with only the corrected images, sent to the same tasks.json. If a response is lost,\n"
            "use task-status on tasks.json."
        )
    return (
        "You supply visual interpretation; AnnoLabel never runs inference.\n"
        f"{view}\n"
        "The top-left image corner is (0,0); x increases right and y down. Use source pixels, not resized viewer pixels.\n"
        "\nResearcher instructions:\n"
        f"{rules.instructions.strip()}\n"
        f"\nObject labels: {labels}.\n"
        "Scene classifications are whole-image labels; they are not restricted by the object labels.\n"
        f"Geometry: {rules.geometry}. "
        + {
            "boxes": "Each object needs a box [x1,y1,x2,y2] or a polygon [[x,y],...].\n",
            "lines": "Each object needs a line [[x,y],...]: ordered points along an open curve, such as a\n"
            "liquid level. A line does not close and gets no box.\n",
        }.get(
            rules.geometry,
            "Each object needs a polygon [[x,y],...]; a missing box is derived from it.\n",
        )
        + f"\nFormat, with invented values:\n{example}\n\n{how}"
        "It is a working copy: edits there are UNSAVED until submit succeeds, and editing it never changes\n"
        "saved annotations. task-status reports saved counts and handles, not this file's contents.\n"
        "Submit a COMPLETE snapshot: omitted objects and classifications are removed.\n"
        "Each object needs a stable unique key and a label. Trace ordered boundary vertices without repeating the first point.\n"
        "The task handle manages hashes and revisions; do not copy them into submissions.\n"
        "Open the returned view to review outlines in the same source coordinate frame. Correct only if needed,\n"
        f"keeping unchanged objects, {again}\n"
        "Use note for uncertainty. Validation checks geometry, not visual accuracy.\n"
    )


def write_bundle(
    image: Image.Image,
    document: Document,
    output: str,
    *,
    rules: Rules,
    prepare: bool = False,
    regions: list[Region] | None = None,
    per_page: int = 2,
    padding: float = 0.25,
    short: bool = False,
    extra_files: dict[str, dict] | None = None,
    original: Path | None = None,
) -> dict:
    """Write into a new directory, staging all files before publishing it.

    A verified PNG of the same source passed as original is linked instead of encoded again.
    """
    if not 1 <= per_page <= 4 or not 0 < padding <= 2:
        raise ValueError("per_page must be 1..4 and padding must be > 0 and <= 2")
    destination = Path(output).expanduser().absolute()
    if destination.exists() or destination.is_symlink():
        raise InputError(
            "OUTPUT_EXISTS",
            f"Output directory already exists: {shown(destination)}.",
            "Pass a new directory with --output; the existing directory was not replaced.",
        )
    if regions is not None and len({r.key for r in regions}) != len(regions):
        raise ValueError("region keys must be unique")
    saved = snapshot(document)
    objects = saved["objects"]
    items = figures(document)
    colors = label_colors([item.label for item in items])
    selected = []
    if not short:
        wanted = (
            [(r.key, "requested region", r.box) for r in regions]
            if regions is not None
            else [(item.key, item.label, _roomy(item, image.size)) for item in items]
        )
        selected = [
            (k, label, _region_crop(k, box, image.size, padding)) for k, label, box in wanted
        ]
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".annolabel-views-", dir=destination.parent))
    packet = Packet(
        image_sha256=document.image.sha256, width=image.width, height=image.height, rules=rules
    )
    jobs: list[Callable] = []  # Encoding and drawing, run side by side at the end.
    try:
        rect = (0, 0, image.width, image.height)
        if original is not None and original.is_file():
            link_or_copy(original, temporary / "original.png")
        elif short:
            png.save(image, temporary / "original.png")
        else:
            jobs.append(partial(png.save, image, temporary / "original.png"))
        packet.views.append(
            View(
                id="original",
                path=str(destination / "original.png"),
                source_rect=rect,
                content_rect=rect,
            )
        )
        if short:
            # One coordinate frame: PNG pixels are oriented source pixels, including at the edges.
            if items:
                png.save(draw_figures(image.copy(), items, colors), temporary / "view.png")
            else:
                link_or_copy(temporary / "original.png", temporary / "view.png")
            packet.views.append(
                View(
                    id="view",
                    path=str(destination / "view.png"),
                    source_rect=rect,
                    content_rect=rect,
                )
            )
        if prepare and not short:

            def write_grid() -> None:
                grid = _ruler(image, rect, "Original oriented pixels: x right, y down", grid=True)
                png.save(grid, temporary / "grid.png")

            jobs.append(write_grid)
            packet.views.append(
                View(
                    id="grid",
                    path=str(destination / "grid.png"),
                    source_rect=rect,
                    content_rect=(
                        MARGIN_X,
                        MARGIN_Y,
                        MARGIN_X + image.width,
                        MARGIN_Y + image.height,
                    ),
                )
            )
        if not short:

            def write_overview() -> None:
                overview = _ruler(
                    draw_figures(image.copy(), items, colors),
                    rect,
                    "Overview: numbered objects; coordinates are ORIGINAL pixels",
                )
                legend = _legend(items, colors, overview.width)
                page = Image.new("RGB", (overview.width, overview.height + legend.height), GROUND)
                page.paste(overview, (0, 0))
                page.paste(legend, (0, overview.height))
                png.save(page, temporary / "overview.png")

            jobs.append(write_overview)
            packet.views.append(
                View(
                    id="overview",
                    path=str(destination / "overview.png"),
                    source_rect=rect,
                    content_rect=(
                        MARGIN_X,
                        MARGIN_Y,
                        MARGIN_X + image.width,
                        MARGIN_Y + image.height,
                    ),
                )
            )

        def write_page(start: int) -> list[View]:
            filename = f"review-{start // per_page + 1:03}.png"
            rows, page_views, offset_y = [], [], 0
            for index, (key, label, crop) in enumerate(selected[start : start + per_page], start):
                pixels = image.crop(crop)
                factor = min(3, 384 / pixels.width, 320 / pixels.height)
                size = (
                    max(1, round(pixels.width * factor)),
                    max(1, round(pixels.height * factor)),
                )
                enlarged = pixels.resize(size, Image.Resampling.NEAREST)
                visible = [items[index]] if regions is None else items
                annotated = draw_figures(
                    enlarged.copy(),
                    visible,
                    colors,
                    origin=crop[:2],
                    scale=(size[0] / pixels.width, size[1] / pixels.height),
                    tags=False,
                )
                title_lines = textwrap.wrap(f"{index + 1}. {key}: {label}", 90)
                heading = 12 + 20 * len(title_lines)
                pair = Image.new(
                    "RGB", (2 * (384 + MARGIN_X) + 12, size[1] + MARGIN_Y + heading), GROUND
                )
                draw = ImageDraw.Draw(pair)
                for line_no, line in enumerate(title_lines):
                    face = text_font(line, 14, "text")
                    if face:
                        write(draw, (8, 4 + 20 * line_no), line, face, "white")
                frame = _ruler(enlarged, crop, "")
                for side, (name, content) in enumerate(
                    [("original", enlarged), ("annotated", annotated)]
                ):
                    x = side * (384 + MARGIN_X + 12)
                    pair.paste(frame, (x, heading))
                    pair.paste(content, (x + MARGIN_X, heading + MARGIN_Y))
                    about = f"{name}; ruler numbers are ORIGINAL pixels"
                    write(draw, (x + 5, heading + 3), about, _font(14), "white")
                    page_views.append(
                        View(
                            id=f"region-{index + 1}-{name}",
                            path=str(destination / filename),
                            source_rect=crop,
                            content_rect=(
                                x + MARGIN_X,
                                offset_y + heading + MARGIN_Y,
                                x + MARGIN_X + size[0],
                                offset_y + heading + MARGIN_Y + size[1],
                            ),
                        )
                    )
                rows.append(pair)
                offset_y += pair.height
            sheet = Image.new("RGB", (max(row.width for row in rows), offset_y), GROUND)
            y = 0
            for row in rows:
                sheet.paste(row, (0, y))
                y += row.height
            png.save(sheet, temporary / filename)
            return page_views

        starts = range(0, len(selected), per_page)
        jobs.extend(partial(write_page, start) for start in starts)
        done = parallel(lambda job: job(), jobs, pixels=image.width * image.height)
        for page_views in done[len(jobs) - len(starts) :]:
            packet.views.extend(page_views)
        pages = [str(destination / f"review-{n + 1:03}.png") for n in range(len(starts))]
        write_json(temporary / "packet.json", packet.model_dump(mode="json"))
        write_json(temporary / "annotations.json", saved)
        write_json(temporary / "schema.json", _schema(Submission if short else Batch))
        guide = (
            "You supply visual interpretation; AnnoLabel never runs inference.\n"
            "Open original.png first. Ruler numbers in grid/review PNGs are ORIGINAL EXIF-oriented pixel coordinates.\n"
            "x increases right; y increases down; bounds include width/height outer edges. Do not use resized viewer pixels.\n"
            "Edit annotations.json as a COMPLETE snapshot: omitted objects/classes are removed. Keep image_sha256 and base_revision.\n"
            "Each object needs a unique stable key (obj1, obj2...), label, and box [x1,y1,x2,y2] and/or polygon [[x,y],...].\n"
            "An open curve is a line [[x,y],...]: ordered points, not closed, with no box.\n"
            "A polygon-only object gets its enclosing box automatically. Include both if the task requires a separately judged box.\n"
            "Trace ordered visible boundary vertices; no repeated first point, self-intersections, holes or disconnected parts.\n"
            "Objects never share identity just because labels match. Use note for uncertainty.\n"
            "Default coordinates are ORIGINAL pixels. Optional view_id selects a packet panel: then ALL that object's geometry\n"
            "uses actual PNG canvas pixels inside content_rect, not ruler numbers or a resized screenshot. --packet is required.\n"
            "Apply validates all objects together, preserving IDs for retained keys and rejecting stale revisions.\n"
            "Open overview and review pages after apply. Check missing/extra objects in the full image, clipped boundaries using\n"
            "the surrounding context, and class meaning. Correct a complete fresh snapshot with the returned revision.\n"
            'Use review --regions FILE for extra padded views: FILE is [{"key":"detail1","box":[x1,y1,x2,y2]}].\n'
            "Do not read implementation source or write crop/CLI scripts; these commands supply those operations.\n"
            "Validation is geometric, not a claim of visual accuracy. Report unresolved uncertainty; do not claim pixel-perfect output.\n"
        )
        if short:
            guide = short_guide(rules, image.size)
            fields = ("classifications", "objects")
            write_json(temporary / "submission.json", {key: saved[key] for key in fields})
        write_text(temporary / "guide.txt", guide)
        for name, data in (extra_files or {}).items():
            if Path(name).name != name or (temporary / name).exists():
                raise ValueError("extra bundle files must use unique plain filenames")
            write_json(temporary / name, data)
        if destination.exists() or destination.is_symlink():
            raise InputError(
                "OUTPUT_EXISTS",
                f"Output directory appeared while writing: {shown(destination)}.",
                "Pass a new directory with --output; the existing directory was not replaced.",
            )
        publish(temporary, destination)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
    return {
        "output": str(destination),
        "packet": str(destination / "packet.json"),
        "original": str(destination / "original.png"),
        "overview": None if short else str(destination / "overview.png"),
        "grid": str(destination / "grid.png") if prepare and not short else None,
        "review_pages": pages,
        "annotations_file": str(destination / "annotations.json"),
        "schema": str(destination / "schema.json"),
        "guide": str(destination / "guide.txt"),
        "revision": saved["base_revision"],
        "image_sha256": document.image.sha256,
        "width": image.width,
        "height": image.height,
        "rules": rules.model_dump(mode="json"),
        "object_count": len(objects),
        "coordinates": "Original EXIF-oriented pixels by default. Read printed ruler values, not scaled viewer coordinates.",
    }
