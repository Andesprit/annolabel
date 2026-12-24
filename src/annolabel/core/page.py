"""Review pages, and the fixes people make in them."""

import hashlib
import json
import os
import webbrowser
from pathlib import Path
from shlex import quote

from pydantic import ValidationError

from annolabel.core.annolabel import AnnoLabel
from annolabel.core.check import describe, find
from annolabel.core.collection import largest, open_all, skipped
from annolabel.core.inputs import parse_json, read_text
from annolabel.modules.batch import batch_document, snapshot
from annolabel.modules.checked import join, kept, object_key
from annolabel.modules.doubt import Look, look, rank
from annolabel.modules.files import write_whole
from annolabel.modules.page import build, picture, picture_size
from annolabel.modules.parallel import parallel
from annolabel.modules.plate import figures
from annolabel.modules.validation import InputError, validation_details
from annolabel.schemas.annotations import Document
from annolabel.schemas.page import Checked, FixedImage, Fixes
from annolabel.schemas.workflow import Batch, ObjectInput
from annolabel.services.images.base import UnreadableImage

MARKER = b'<meta name="generator" content="AnnoLabel">'


def content_key(classifications: list[dict], objects: list[dict]) -> str:
    """Identify labels by their content, however the numbers were written."""

    def number(value: object) -> object:
        if isinstance(value, dict):
            return {k: number(v) for k, v in value.items() if v is not None}
        if isinstance(value, (list, tuple)):
            return [number(v) for v in value]
        return round(float(value), 2) if isinstance(value, (int, float)) else value

    return json.dumps(number([classifications, objects]), sort_keys=True, ensure_ascii=False)


def _head(path: Path) -> bytes:
    with path.open("rb") as handle:
        return handle.read(400)


def make_page(source: str, output: str | None = None, *, open_page: bool = False) -> dict:
    """Write one HTML file that shows every image and lets a person fix the labels.

    :param source: Image or folder.
    :param output: HTML file; an older page is replaced, any other file never is.
    :param open_page: Whether to open the page in the default browser.
    :returns: Page path, size and number of findings.
    """
    path = Path(source).expanduser().resolve(strict=True)
    destination = Path(output or f"{path.name}-labels.html").expanduser().absolute()
    if destination.suffix.lower() not in {".html", ".htm"}:
        raise ValueError("output must end with .html")
    if destination.exists() and MARKER not in _head(destination):
        raise InputError(
            "OUTPUT_EXISTS",
            f"{str(destination)!r} exists and is not a review page.",
            "Pass another --output path; the file was not replaced.",
        )
    root, kits, left_out = open_all(source)
    findings = find(kits)
    doubts = _doubts(kits)
    left, tally = _progress(root, kits)
    longest = picture_size(len(kits))

    def one(index: int) -> tuple[dict, bytes] | UnreadableImage:
        kit = kits[index]
        try:
            thumb, data = picture(kit.image, 176, 70), picture(kit.image, longest)
        except UnreadableImage as error:
            return error
        kit.release()
        info = kit.document.image
        saved = snapshot(kit.document)
        done = {o["key"] for o in kept(kit.checked, saved["objects"])}
        objects = [
            {"box": None, "polygon": None, "line": None, **o, "note": o.get("note")}
            for o in saved["objects"]
        ]
        item = {
            "path": str(kit.path),
            "name": kit.path.relative_to(root).as_posix(),
            "width": info.width,
            "height": info.height,
            "sha": info.sha256,
            "revision": saved["base_revision"],
            "saved": kit.sidecar.exists(),
            "scenes": saved["classifications"],
            "objects": objects,
            "doubts": [list(d) for d in doubts[index]],
            "checked": sorted(done),
            "findings": [describe(f) for f in findings[index]],
            "thumb": thumb.decode(),
        }
        return item, data

    pages = parallel(one, range(len(kits)), pixels=largest(kits))
    broken = [p for p in pages if isinstance(p, UnreadableImage)]
    left_out += [skipped(error) for error in broken]
    pages = [p for p in pages if not isinstance(p, UnreadableImage)]
    if not pages:
        raise broken[0]
    write_whole(
        destination,
        *build([p[0] for p in pages], [p[1] for p in pages], str(path), path.name, tally),
    )
    if open_page:
        webbrowser.open(destination.as_uri())
    return {
        "page": str(destination),
        "images": len(pages),
        **({"skipped": left_out} if left_out else {}),
        "objects": sum(len(p[0]["objects"]) for p in pages),
        "findings": sum(len(p[0]["findings"]) for p in pages),
        **({"checked": total - left} if (total := sum(len(d) for d in doubts)) > left else {}),
        "megabytes": round(destination.stat().st_size / 1e6, 1),
        "next": f"Open {quote(str(destination))} in a browser. Fixes made there are saved to a "
        "file; put them into the labels with: annolabel fix FIXES_JSON",
    }


def _doubts(kits: list[AnnoLabel]) -> list[list[tuple[float, str, str | None]]]:
    """Measure every object once, then compare it with the others of the whole set."""

    def one(kit: AnnoLabel) -> list[Look]:
        items = figures(kit.document)
        if not items:
            return []
        try:
            return look(items, kit.image)
        except UnreadableImage:
            return []  # The page itself reports it as skipped.
        finally:
            kit.release()

    looks = parallel(one, kits, pixels=largest(kits))
    ranked = iter(rank([item for items in looks for item in items]))
    return [[next(ranked) for _ in items] for items in looks]


def _progress(root: Path, kits: list[AnnoLabel]) -> tuple[int, dict | None]:
    """Count labels nobody checked, and find the random looks that still speak for them.

    A new run of the agent changes the unchecked labels. Then the old looks say nothing about
    them, and the page has to start counting again.
    """
    rest, samples = [], []
    for kit in kits:
        objects = snapshot(kit.document)["objects"]
        done = {o["key"] for o in kept(kit.checked, objects)}
        name = kit.path.relative_to(root).as_posix()
        rest.extend([name, o["key"], object_key(o)] for o in objects if o["key"] not in done)
        if kit.checked and kit.checked.sample:
            samples.append(kit.checked.sample)
    digest = hashlib.sha256(json.dumps(rest).encode()).hexdigest()
    tally = next((s for s in samples if s.rest == digest), None)
    return len(rest), tally.model_dump() if tally else {"looked": 0, "wrong": 0, "rest": digest}


def apply_fixes(path: str) -> dict:
    """Put hand-made fixes into the sidecars, and remember what the person checked.

    :param path: File saved by a review page.
    :returns: Number of images changed, and the images that could not be fixed with the reason.
    """
    data = parse_json(read_text(path, "fixes"), f"fixes file {path!r}")
    try:
        fixes = Fixes.model_validate(data)
    except ValidationError as error:
        raise InputError(
            "VALIDATION_ERROR",
            f"{path!r} is not a fixes file from a review page.",
            "Pass the annolabel-fixes file that the page saved in your downloads folder.",
            validation_details(error),
        ) from None
    ready, problems = [], []
    for item in fixes.images:
        try:
            kit = AnnoLabel(item.image)
            ready.append((kit, item, *_fixed(kit, item)))
        except (OSError, ValueError) as error:
            problems.append(f"{item.image}: {error}")
    if not ready:
        raise InputError(
            "FIXES_NOT_APPLIED",
            f"None of the {len(fixes.images)} images could be fixed. Nothing was saved.",
            "Make a new page with annolabel page and repeat the fixes for the named images.",
            problems,
        )
    changed = []
    for kit, item, document, record in ready:
        # Labels first: after a stop in between, the same file can be run again.
        if document is not None:
            kit.check_unchanged()
            kit._save(document.annotations)
            changed.append(kit)
        if record != kit.checked:
            kit.save_checked(record)
    if fixes.sample and not problems:
        _remember(fixes, ready[-1][0])
    folders = [str(Path(item.image).parent) for item in fixes.images]
    source = os.path.commonpath(folders) if len(folders) > 1 else fixes.images[0].image
    return {
        "status": "attention" if problems else "saved",
        "images": len(changed),
        "already_saved": len(ready) - len(changed),
        **({"not_saved": problems} if problems else {}),
        "sidecars": [str(kit.sidecar) for kit in changed],
        "next": (
            "The images in not_saved kept their labels; every other image is saved. Make a new page "
            "with annolabel page and repeat the fixes for those images."
            if problems
            else f"annolabel export {quote(fixes.source or source)} --output NEW_DATASET"
        ),
    }


def _remember(fixes: Fixes, kit: AnnoLabel) -> None:
    """Keep the count of random looks, tied to the labels that are still unchecked."""
    try:
        root, kits, _ = open_all(fixes.source or str(kit.path))
        _, tally = _progress(root, kits)
    except (OSError, ValueError):
        return  # The fixes are saved; only the estimate starts again on the next page.
    sample = fixes.sample.model_copy(update={"rest": tally["rest"]})
    kit.save_checked(kit.checked.model_copy(update={"sample": sample}))


def _fixed(kit: AnnoLabel, item: FixedImage) -> tuple[Document | None, Checked]:
    """Validate one image; None means that the labels already look like this."""
    current = snapshot(kit.document)
    now = content_key(current["classifications"], current["objects"])
    wanted = item.model_dump(mode="json")
    earlier = [json.loads(text) for text in wanted["earlier"]]
    known = {content_key(e["classifications"], e["objects"]) for e in earlier}
    start = json.loads(item.start) if item.start else None
    scenes, objects = wanted["classifications"], wanted["objects"]
    if item.image_sha256 != kit.document.image.sha256:
        raise ValueError("the picture was replaced after the page was made")
    if (
        item.base_revision != current["base_revision"]
        and now not in known
        and now != content_key(scenes, objects)
    ):
        if start is None:
            raise ValueError("the labels changed after the page was made")
        bases = [start["objects"], *(e["objects"] for e in earlier)]
        objects, conflicts = join(bases, objects, current["objects"], kit.checked)
        if conflicts:
            raise ValueError("; ".join(conflicts))
        old = {s["label"] for s in start["classifications"]}
        mine = {s["label"]: s for s in scenes}
        theirs = {s["label"]: s for s in current["classifications"]}
        # Drop what either side removed, and keep what either side added.
        scenes = [s for name, s in {**theirs, **mine}.items()
                  if name not in old or (name in mine and name in theirs)]  # fmt: skip
    target = Batch(
        image_sha256=item.image_sha256,
        base_revision=current["base_revision"],
        classifications=scenes,
        objects=objects,
    )
    document = batch_document(target, kit.document)
    after = snapshot(document)
    record = _record(kit, item, start["objects"] if start else current["objects"], after["objects"])
    if content_key(after["classifications"], after["objects"]) == now:
        return None, record
    return document, record


def _record(kit: AnnoLabel, item: FixedImage, start: list[dict], after: list[dict]) -> Checked:
    """Add to what a person checked before: right answers, corrections and removals."""
    old = kit.checked or Checked(image_sha256=item.image_sha256)
    first = {o["key"]: object_key(o) for o in start}
    mine = {o.key: object_key(o) for o in item.objects}
    before = {o["key"] for o in kept(old, after)}
    done = [
        o
        for o in after
        if o["key"] in before
        or (mine.get(o["key"]) == object_key(o))
        and (o["key"] in item.right or first.get(o["key"]) != object_key(o))
    ]
    gone = {object_key(o): o for o in old.removed}
    gone.update({object_key(o): ObjectInput(**o) for o in start if o["key"] not in mine})
    there = {object_key(o) for o in after}
    return Checked(
        image_sha256=item.image_sha256,
        objects=done,
        removed=[o for key, o in gone.items() if key not in there],
        sample=old.sample,
    )
