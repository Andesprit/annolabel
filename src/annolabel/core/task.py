"""Short annotation tasks with immutable checkpoints and compact receipts."""

import difflib
import hashlib
import json
import shutil
import unicodedata
from pathlib import Path
from uuid import uuid4

from PIL import Image
from pydantic import ValidationError

from annolabel.core.annolabel import CHECKED
from annolabel.core.check import quick_check
from annolabel.core.collection import largest, skipped
from annolabel.core.inputs import parse_json, read_model, read_text
from annolabel.core.workflow import Workflow
from annolabel.modules.batch import batch_document, parse_snapshot, revision, snapshot
from annolabel.modules.discovery import IMAGE_SUFFIXES, discover_images
from annolabel.modules.files import decode, quote, shown, write_json, write_text
from annolabel.modules.parallel import parallel
from annolabel.modules.validation import InputError, validation_details
from annolabel.modules.views import short_guide
from annolabel.schemas.task import FolderTaskEntry, FolderTaskIndex, Submission, TaskHandle
from annolabel.schemas.workflow import Batch, Packet
from annolabel.services.images.base import UnreadableImage


class TaskError(InputError):
    """Actionable task failure without implementation details."""


def _context(result: dict, image: str) -> dict:
    """Point a reply at its checkpoint guide and working copy; legacy bundles lack them."""
    task = Path(result["task"])
    guide, submission = task.parent / "guide.txt", task.parent / "submission.json"
    if not submission.is_file():
        return result
    submit = f"annolabel submit {quote(str(task))} --file {quote(str(submission))}"
    record = Path(image + CHECKED)
    if result["status"] == "ready" and record.is_file():
        checked = len(json.loads(decode(record.read_bytes())).get("objects", []))
        result = {**result, "checked_by_a_person": checked}
    export = f"annolabel export {quote(image)} --output NEW_DATASET"
    if result["status"] == "ready":
        next_step = (
            f"Read {quote(str(guide))}, open {quote(result['view'])}, edit {quote(str(submission))} "
            f"as a complete snapshot, then run {submit}."
            + (
                f" A person already checked {checked} objects here: keep them as they are in the file."
                if "checked_by_a_person" in result
                else ""
            )
        )
    elif result["passes_left"]:
        doubts = (
            "The findings name labels that are probably wrong; look at them first. "
            if result.get("findings")
            else ""
        )
        next_step = (
            f"{doubts}Open {quote(result['view'])} to review. If a correction is needed, edit "
            f"{quote(str(submission))} and run {submit}; otherwise stop and run {export}."
        )
    else:
        next_step = (
            f"Open {quote(result['view'])} to review. No passes are left: stop labeling, report "
            f"any uncertainty, then run {export}."
        )
    return {**result, "guide": str(guide), "submission": str(submission), "next": next_step}


def start_task(
    image: str,
    output: str,
    *,
    instructions: str | None = None,
    categories: str | None = None,
    geometry: str = "both",
    max_passes: int = 2,
) -> dict:
    """Create a coordinate view and immutable initial task handle."""
    if Path(image).expanduser().is_dir():
        return _start_folder(
            image,
            output,
            instructions=instructions,
            categories=categories,
            geometry=geometry,
            max_passes=max_passes,
        )
    workflow = Workflow(image)
    output_path = Path(output).expanduser().absolute()
    handle = TaskHandle(
        image=str(workflow.path),
        snapshot=str(output_path / "annotations.json"),
        packet=str(output_path / "packet.json"),
        max_passes=max_passes,
    )
    workflow.prepare(
        str(output_path),
        instructions=instructions,
        categories=categories,
        geometry=geometry,
        short=True,
    )
    try:
        write_json(output_path / "task.json", handle.model_dump(mode="json"))
    except BaseException:
        shutil.rmtree(output_path)
        raise
    return _context(
        {
            "status": "ready",
            "task": str(output_path / "task.json"),
            "view": str(output_path / "view.png"),
            "width": workflow.image.width,
            "height": workflow.image.height,
            "passes_left": max_passes,
        },
        str(workflow.path),
    )


def _start_folder(
    source: str,
    output: str,
    *,
    instructions: str | None,
    categories: str | None,
    geometry: str,
    max_passes: int,
) -> dict:
    source_path = Path(source).expanduser().resolve(strict=True)
    output_path = Path(output).expanduser().absolute()
    if output_path.exists() or output_path.is_symlink():
        raise InputError(
            "OUTPUT_EXISTS",
            f"Output directory already exists: {shown(output_path)}.",
            "Pass a new directory with --output; the existing directory was not replaced.",
        )
    images = discover_images(source_path, output_path.resolve())
    if not images:
        raise InputError(
            "NO_IMAGES",
            f"No source images found in input directory {shown(source_path)}.",
            "Pass a folder containing source images (supported extensions: "
            + ", ".join(sorted(IMAGE_SUFFIXES))
            + "); generated AnnoLabel bundles are excluded. Retry annolabel task FOLDER --output NEW_DIR.",
        )
    output_path.mkdir(parents=True)
    try:

        def start(number: int) -> dict | UnreadableImage:
            try:
                return start_task(
                    str(images[number - 1]),
                    str(output_path / f"{number:06d}"),
                    instructions=instructions,
                    categories=categories,
                    geometry=geometry,
                    max_passes=max_passes,
                )
            except UnreadableImage as error:
                return error

        results = parallel(start, range(1, len(images) + 1), pixels=_largest_file(images))
        left_out = [skipped(r) for r in results if isinstance(r, UnreadableImage)]
        if len(left_out) == len(images):
            raise results[0]
        ready = [(i, r) for i, r in zip(images, results) if not isinstance(r, UnreadableImage)]
        images, results = [i for i, _ in ready], [r for _, r in ready]
        rules = read_model(
            str(Path(results[0]["task"]).parent / "packet.json"), Packet, "packet", ""
        ).rules
        guide = output_path / "guide.txt"
        write_text(guide, short_guide(rules))
        entries = [
            FolderTaskEntry(
                image=str(image),
                **{key: result[key] for key in FolderTaskEntry.model_fields if key != "image"},
            )
            for image, result in zip(images, results)
        ]
        index = FolderTaskIndex(source=str(source_path), tasks=entries)
        index_path = output_path / "tasks.json"
        write_json(index_path, index.model_dump(mode="json"))
        working_copy = output_path / "submission.json"
        write_json(
            working_copy,
            {
                "images": {
                    image.relative_to(source_path).as_posix(): json.loads(
                        decode(Path(result["submission"]).read_bytes())
                    )
                    for image, result in zip(images, results)
                }
            },
        )
    except BaseException:
        shutil.rmtree(output_path)
        raise
    checked = sum(result.get("checked_by_a_person", 0) for result in results)
    return {
        "status": "ready",
        "index": str(index_path),
        "source": str(source_path),
        "images": len(entries),
        **({"skipped": left_out} if left_out else {}),
        **({"checked_by_a_person": checked} if checked else {}),
        "tasks": [entry.model_dump() for entry in entries],
        "guide": str(guide),
        "submission": str(working_copy),
        "next_task": entries[0].task,
        "next": (
            f"Read {quote(str(guide))}, open the view of every task, and write all labels "
            f"into {quote(str(working_copy))}. Then save the whole folder at once: annolabel submit "
            f"{quote(str(index_path))} --file {quote(str(working_copy))}. To label one image at a "
            f"time, submit its own task, for example {quote(entries[0].task)}."
            + (
                f" A person already checked {checked} objects: keep them as they are in the file."
                if checked
                else ""
            )
        ),
    }


def _largest_file(images: list[Path]) -> int:
    """Read only the headers, to know how many pictures fit in memory together."""

    def pixels(path: Path) -> int:
        try:
            with Image.open(path) as image:
                return image.width * image.height
        except (OSError, ValueError, Image.DecompressionBombError):
            return 0

    return max(parallel(pixels, images))


def _folder_next(current: dict, index: str) -> str:
    """Lead to one pending image's own context, then back to folder progress."""
    if "submission" in current:
        step = current["next"]
    else:
        step = (
            f"Run annolabel task-status {quote(current['task'])} for its next step, then submit it "
            f"with annolabel submit {quote(current['task'])} --file ANNOTATIONS_JSON."
        )
    return f"{step} Then run annolabel task-status {quote(index)} for folder progress."


def _folder_index(path: str) -> FolderTaskIndex | None:
    try:
        data = parse_json(read_text(path, "task handle"), f"task handle {shown(path)}")
    except InputError:
        # Non-index inputs retain the existing per-image task diagnostics.
        return None
    if isinstance(data, dict) and data.get("kind") == "folder":
        return read_model(
            path,
            FolderTaskIndex,
            "folder task index",
            "Pass the tasks.json returned by annolabel task FOLDER; restore the original "
            "index if it was changed. Submit snapshots using its per-image task.json handles.",
        )
    return None


def task_status(path: str) -> dict:
    """Recover one image checkpoint or the current progress of a folder index."""
    index = _folder_index(path)
    return _folder_status(path, index) if index is not None else Task(path).status()


def submit_task(
    path: str, payload: str, *, allow_empty: bool = False, replace_checked: bool = False
) -> dict:
    """Submit one image, or every image of a folder task in one call."""
    index = _folder_index(path)
    if index is None:
        return Task(path, replace_checked).submit(payload, allow_empty=allow_empty)
    data = parse_json(payload, "--file")
    if isinstance(data, dict) and "images" in data:
        return _submit_folder(path, index, data["images"], allow_empty, replace_checked)
    status = _folder_status(path, index)
    raise TaskError(
        "IMAGE_TASK_REQUIRED",
        f"{shown(path)} is a folder task, but the file has the labels of one image.",
        'Send {"images": {"photo.jpg": {"classifications": [], "objects": []}}} to label many '
        f"images at once, or run annolabel task-status {quote(path)} and use a per-image task "
        "handle. " + status["next"],
    )


def _submit_folder(
    path: str, index: FolderTaskIndex, images: object, allow_empty: bool, replace_checked: bool
) -> dict:
    """Check every image first; save only when all of them are valid."""
    if not isinstance(images, dict) or not images:
        raise TaskError(
            "VALIDATION_ERROR",
            '"images" must hold at least one image name with its labels.',
            'Use names relative to the folder: {"images": {"photo.jpg": {...}}}.',
        )
    source = Path(index.source)
    handles = {}
    for number, entry in enumerate(index.tasks, 1):
        handles[Path(entry.image).relative_to(source).as_posix()] = entry.task
        handles.setdefault(f"{number:06d}", entry.task)
    # macOS stores accents as separate characters; the same name typed elsewhere must match.
    plain = {unicodedata.normalize("NFC", name): name for name in handles}
    images = {
        name if name in handles else plain.get(unicodedata.normalize("NFC", name), name): value
        for name, value in images.items()
    }
    problems = []
    for name in images:
        if name not in handles:
            close = difflib.get_close_matches(name, handles, 1)
            hint = f"; did you mean {close[0]!r}?" if close else ""
            problems.append(f"{name}: no such image in this folder task{hint}")
    known = [name for name in images if name in handles]
    refused: set[str] = set()

    def check(name: str) -> tuple[str, "Task | None", object]:
        try:
            task = Task(handles[name], replace_checked).latest()
            return name, task, task.plan(json.dumps(images[name]), allow_empty=allow_empty)
        except InputError as error:
            refused.add(error.code)
            return name, None, error.details or [str(error)]
        except (OSError, ValueError) as error:
            return name, None, [str(error)]

    checked = parallel(check, known)
    for name, task, details in checked:
        if task is None:
            problems.extend(f"{name}: {detail}" for detail in details)
    if problems:
        raise TaskError(
            "VALIDATION_ERROR",
            f"{len(problems)} problems in the folder submission. Nothing was saved.",
            "Correct the listed fields and submit the same file again. No pass was used."
            + (
                " Keep what a person checked, or leave those images out; add --replace-checked only "
                "when the person asks to throw their corrections away."
                if "CHECKED_BY_A_PERSON" in refused
                else ""
            )
            + (
                " Add --allow-empty only when removing every object of an image is intended."
                if "OBJECTS_REMOVED" in refused
                else ""
            ),
            problems,
        )
    empty = [
        name
        for name, _, plan in checked
        if "document" in plan and not plan["document"].annotations and not plan["batch"].objects
    ]
    if len(empty) == len(checked) and all(not task.snapshot.objects for _, task, _ in checked):
        raise TaskError(
            "NOTHING_TO_SAVE",
            "The file has no labels for any image, so nothing was saved.",
            f"Write the labels into it first; the guide is {quote(str(Path(path).parent / 'guide.txt'))}. "
            "To save an image as empty on purpose, submit it with its own task.json.",
        )
    results = parallel(
        lambda item: item[1].commit(item[2]),
        checked,
        pixels=largest([task.workflow for _, task, _ in checked]),
    )
    saved = [r for r, (_, _, plan) in zip(results, checked) if "document" in plan]
    keep = ("task", "view", "objects", "passes_left", "warnings", "findings")
    folder = quote(index.source)
    findings = sum(len(r.get("findings", [])) for r in results)
    done = _folder_status(path, index)
    return {
        "status": "saved",
        "saved": len(saved),
        "unchanged": len(results) - len(saved),
        "objects": sum(r["objects"] for r in results),
        "findings": findings,
        "totals": done["totals"],
        **(
            {
                "warnings": [
                    f"{len(empty)} images were saved without any label: {', '.join(empty[:5])}"
                    + (" and more." if len(empty) > 5 else ".")
                ]
            }
            if empty
            else {}
        ),
        "images": {
            name: {key: result[key] for key in keep if key in result}
            for (name, _, _), result in sorted(
                zip(checked, results), key=lambda pair: not pair[1].get("findings")
            )
        },
        "next": (
            "Open each view to review. Images with findings come first. "
            + (
                f"To correct some images, submit a file with only those images to {quote(path)}; "
                "the others stay as they are. "
                if any(r["passes_left"] for r in results)
                else "No passes are left for these images: a person can still fix labels on the page. "
            )
            + f"Then run annolabel check {folder}, and annolabel page {folder} for a person."
        ),
    }


def _folder_status(path: str, index: FolderTaskIndex) -> dict:
    entries, pending = [], None
    for entry in index.tasks:
        try:
            task = Task(entry.task)
            if task.handle.image != entry.image:
                raise TaskError(
                    "TASK_CONFLICT",
                    f"Folder entry {shown(entry.image)} points to a task for {shown(task.handle.image)}.",
                    f"Restore the matching per-image handle in {shown(path)} and rerun task-status.",
                )
            current = task.status()
            if not Path(current["view"]).is_file():
                raise TaskError(
                    "IO_ERROR",
                    f"Task view is unavailable: {shown(current['view'])}.",
                    f"Restore the view {shown(current['view'])}, then run annolabel task-status {quote(path)}.",
                )
            if pending is None and current["status"] != "saved":
                pending = current
            entries.append(
                {
                    "image": entry.image,
                    "state": "saved" if current["status"] == "saved" else "pending",
                    **{key: current[key] for key in ["task", "view", "objects", "passes_left"]},
                }
            )
        except (OSError, ValueError, KeyError, TypeError) as error:
            if isinstance(error, InputError):
                failure = {"error": str(error), "code": error.code, "recovery": error.recovery}
                if error.details is not None:
                    failure["details"] = error.details
            else:
                failure = {
                    "error": f"Cannot read checkpoint for task {shown(entry.task)}.",
                    "code": "IO_ERROR" if isinstance(error, OSError) else "VALIDATION_ERROR",
                    "recovery": f"Restore checkpoint files for {shown(entry.task)}, then run "
                    f"annolabel task-status {quote(path)}; do not reconstruct revisions.",
                }
                if isinstance(error, OSError):
                    failure["error"] += (
                        f" File {shown(error.filename or entry.task)}: {error.strerror or 'unavailable'}."
                    )
                elif isinstance(error, ValidationError):
                    failure["details"] = validation_details(error)
            entries.append(
                {
                    "image": entry.image,
                    "task": entry.task,
                    "view": entry.view,
                    "state": "error",
                    "objects": None,
                    "passes_left": None,
                    **failure,
                }
            )
    saved = sum(entry["state"] == "saved" for entry in entries)
    errors = any(entry["state"] == "error" for entry in entries)
    if pending:
        next_step = _folder_next(pending, path)
    elif errors:
        next_step = f"Resolve the per-image errors, then run annolabel task-status {quote(path)}."
    else:
        next_step = f"annolabel export {quote(index.source)} --output NEW_DATASET"
    return {
        "status": "attention" if errors else ("complete" if saved == len(entries) else "ready"),
        "index": str(Path(path).expanduser().absolute()),
        "source": index.source,
        "tasks": entries,
        "totals": {"images": len(entries), "saved": saved, "pending": len(entries) - saved},
        "next_task": pending["task"] if pending else None,
        "next": next_step,
    }


class Task:
    """Read or submit a task checkpoint; serialize writers for each source image."""

    def __init__(self, path: str, replace_checked: bool = False) -> None:
        self.path = Path(path).expanduser().absolute()
        self.replace_checked = replace_checked
        self.handle = read_model(
            str(self.path),
            TaskHandle,
            "task handle",
            "Pass the task.json returned by annolabel task, submit, or task-status; "
            "do not pass a categories file, snapshot, or packet.",
        )
        self.workflow = Workflow(self.handle.image)
        self.snapshot = read_model(
            self.handle.snapshot,
            Batch,
            "task snapshot",
            "Restore the task snapshot from this checkpoint; do not reconstruct hashes or revisions.",
        )
        self.next_dir = self.path.parent / f"pass{self.handle.pass_count + 1}"

    def _committed(self) -> bool:
        """Tell whether the next pass was saved.

        A pass that was killed after drawing its view, but before saving the labels, left a
        directory whose labels never reached the sidecar. It is set aside, and the same
        submission can be sent again.
        """
        if not self.next_dir.exists():
            return False
        saved = json.loads(decode((self.next_dir / "receipt.json").read_bytes()))["saved_revision"]
        now = revision(self.workflow.document)
        if now == saved or now != self.snapshot.base_revision or (self.next_dir / "pass2").exists():
            return True
        self.next_dir.rename(f"{self.next_dir}-unfinished-{uuid4().hex[:6]}")
        return False

    def _check_current(self, expected_revision: str) -> None:
        if (
            self.snapshot.image_sha256 != self.workflow.document.image.sha256
            or expected_revision != revision(self.workflow.document)
        ):
            raise TaskError(
                "TASK_CONFLICT",
                "Source image or annotations changed since this checkpoint.",
                "Stop and reconcile the changed source; do not overwrite it or reconstruct hashes.",
            )

    def status(self) -> dict:
        """Recover the latest committed receipt without resubmitting geometry."""
        if self._committed():
            receipt = json.loads(decode((self.next_dir / "receipt.json").read_bytes()))
            next_task = Task(receipt["result"]["task"])
            return next_task.status()
        self._check_current(self.snapshot.base_revision)
        receipt_path = self.path.parent / "receipt.json"
        if receipt_path.exists():
            return _context(
                json.loads(decode(receipt_path.read_bytes()))["result"], self.handle.image
            )
        return _context(
            {
                "status": "ready",
                "task": str(self.path),
                "view": str(self.path.parent / "view.png"),
                "objects": len(self.snapshot.objects),
                "passes_left": self.handle.max_passes - self.handle.pass_count,
            },
            self.handle.image,
        )

    def latest(self) -> "Task":
        """Follow the saved receipts to the newest checkpoint of this image."""
        task = self
        while task._committed():
            receipt = json.loads(decode((task.next_dir / "receipt.json").read_bytes()))
            task = Task(receipt["result"]["task"], self.replace_checked)
        return task

    def submit(self, payload: str, *, allow_empty: bool = False) -> dict:
        """Validate and save all annotations; an identical retry replays its receipt."""
        return self.commit(self.plan(payload, replay=True, allow_empty=allow_empty))

    def plan(self, payload: str, *, replay: bool = False, allow_empty: bool = False) -> dict:
        """Validate a submission without saving; the result goes to commit.

        :param payload: Submission JSON.
        :param replay: Whether this checkpoint itself was named, so a used one is an error.
        :param allow_empty: Whether the submission may remove every saved object.
        """
        try:
            submission = Submission.model_validate_json(payload)
        except ValidationError:
            submission = parse_snapshot(
                payload,
                self.workflow.document,
                self.workflow._packet(self.handle.packet),
                short=True,
            )
        # Without lines the digest is the one 0.5.1 wrote, so its receipts still replay.
        lines = any(o.line for o in submission.objects)
        plain = submission.model_dump_json(
            exclude=None if lines else {"objects": {"__all__": {"line"}}}
        )
        digest = hashlib.sha256(plain.encode()).hexdigest()
        if self._committed():
            receipt = json.loads(decode((self.next_dir / "receipt.json").read_bytes()))
            if receipt["submission_sha256"] != digest:
                raise TaskError(
                    "CHECKPOINT_USED",
                    "This checkpoint already saved a different submission.",
                    f"Run annolabel task-status {quote(str(self.path))} and use the returned task for a correction.",
                )
            self._check_current(receipt["saved_revision"])
            return {"result": receipt["result"]}
        packet = self.workflow._packet(self.handle.packet)
        batch = Batch(
            image_sha256=self.snapshot.image_sha256,
            base_revision=self.snapshot.base_revision,
            **submission.model_dump(),
        )
        if not replay and self.handle.pass_count:
            # A folder file repeats finished images; the same labels do not use another pass.
            self._check_current(self.snapshot.base_revision)
            if batch_document(batch, self.workflow.document, packet) == self.workflow.document:
                return {"result": self.status()}
        if self.handle.pass_count >= self.handle.max_passes:
            raise TaskError(
                "PASS_LIMIT",
                "This task has used its allowed annotation passes.",
                "Stop labeling and report any remaining uncertainty. Export is still available.",
            )
        self._check_current(self.snapshot.base_revision)
        document = batch_document(batch, self.workflow.document, packet)
        self.workflow.guard_checked(document, self.replace_checked)
        if self.snapshot.objects and not batch.objects and not allow_empty:
            removed = json.dumps([o.key for o in self.snapshot.objects], ensure_ascii=False)
            raise TaskError(
                "OBJECTS_REMOVED",
                f"This snapshot would remove every saved object: {removed}.",
                f"Keep the objects {removed} in the complete snapshot, or rerun annolabel submit "
                f"{quote(str(self.path))} --file ANNOTATIONS_JSON --allow-empty to remove them "
                "intentionally. Nothing was saved and no pass was used.",
            )
        return {"document": document, "batch": batch, "digest": digest}

    def commit(self, plan: dict) -> dict:
        """Save a validated plan and render its view."""
        if "result" in plan:
            return _context(plan["result"], self.handle.image)
        document = plan["document"]
        previous = {obj.key: obj for obj in self.snapshot.objects}
        current = {obj.key: obj for obj in Batch.model_validate(snapshot(document)).objects}
        changes = {
            "added": [key for key in current if key not in previous],
            "changed": [
                key for key in current if key in previous and current[key] != previous[key]
            ],
            "removed": [key for key in previous if key not in current],
        }
        next_handle = TaskHandle(
            image=self.handle.image,
            snapshot=str(self.next_dir / "annotations.json"),
            packet=str(self.next_dir / "packet.json"),
            pass_count=self.handle.pass_count + 1,
            max_passes=self.handle.max_passes,
        )
        result = {
            "status": "saved",
            "task": str(self.next_dir / "task.json"),
            "view": str(self.next_dir / "view.png"),
            "objects": len(current),
            "passes_left": next_handle.max_passes - next_handle.pass_count,
            "changes": changes,
        }
        if changes["removed"]:
            removed = json.dumps(changes["removed"], ensure_ascii=False)
            result["warnings"] = [
                f"Removed saved objects: {removed}. Omitted objects are deleted. The labels from "
                f"before are still in {quote(str(self.path.parent / 'submission.json'))}."
            ]
        findings = quick_check(document, self.workflow.image)
        if findings:
            result["findings"] = findings
        receipt = {
            "submission_sha256": plan["digest"],
            "saved_revision": revision(document),
            "result": result,
        }
        self.workflow.apply(
            plan["batch"].model_dump_json(),
            output=str(self.next_dir),
            packet_path=self.handle.packet,
            short=True,
            extra_files={"task.json": next_handle.model_dump(), "receipt.json": receipt},
            original=self.path.parent / "original.png",
            replace_checked=self.replace_checked,
        )
        self.workflow.release()
        return _context(result, self.handle.image)
