"""Command line entry point: JSON answers on stdout, one JSON error on stderr."""

import argparse
import difflib
import errno
import json
import sys

# Heavier modules load inside each command, so help and version answer at once.

HELP = """\
Label images with a vision agent, check the labels, and export a dataset.
Runs on this computer and sends nothing. Your agent does: a cloud model gets every
photo the agent opens. Answers are JSON.

Start here
  demo              See the whole path on three sample pictures
  task              Start labeling one image or a whole folder
  submit            Save the labels and get a picture to review
  task-status       Get the latest task and view again

Look and fix
  check             Find labels that are probably wrong
  page              Make an HTML page to look at labels and fix them by hand
  fix               Put the fixes from that page into the labels
  plate             Make a picture with a key, to share

Use the labels
  export            Write COCO, YOLO, Pascal VOC, masks or Label Studio tasks

One label at a time
  info label box polygon link remove render mask

Full packets with crops
  prepare apply review

Every command explains itself: annolabel task --help
"""

REPLACE_CHECKED = "Allow changes to labels that a person checked; only when that person asks"

EXAMPLES = {
    "demo": "annolabel demo --open",
    "task": "annolabel task photo.jpg --output work/photo\n  annolabel task photos/ --output work/photos",
    "submit": "annolabel submit work/photo/task.json --file labels.json",
    "task-status": "annolabel task-status work/photo/task.json",
    "check": "annolabel check photos/",
    "page": "annolabel page photos/ --open",
    "fix": "annolabel fix ~/Downloads/annolabel-fixes-20270101-120000.json",
    "plate": "annolabel plate photo.jpg --output plate.png\n  annolabel plate photos/ --output plates",
    "export": "annolabel export photos/ --output dataset\n  annolabel export photos/ --output dataset --format yolo --val 0.2",
    "info": "annolabel info photo.jpg",
    "label": "annolabel label photo.jpg --label outdoor",
    "box": "annolabel box photo.jpg --label car --xyxy 50 30 250 180",
    "polygon": "annolabel polygon photo.jpg --label leaf --points '[[25,40],[60,20],[90,45],[60,90]]'",
    "link": "annolabel link photo.jpg --ids BOX_ID POLYGON_ID",
    "remove": "annolabel remove photo.jpg --id ANNOTATION_ID",
    "render": "annolabel render photo.jpg --output preview.png",
    "mask": "annolabel mask photo.jpg --id POLYGON_ID --output mask.png",
    "prepare": "annolabel prepare photo.jpg --output work/prepared",
    "apply": "annolabel apply photo.jpg --file annotations.json --packet work/prepared/packet.json",
    "review": "annolabel review photo.jpg --output work/review",
}


class _ArgumentParser(argparse.ArgumentParser):
    """Usage errors stay plain text and end with a command that works."""

    def error(self, message: str) -> None:
        command = self.prog.rpartition(" ")[2]
        if command in EXAMPLES:
            self.exit(2, f"annolabel {command}: {message}\n\nExample:\n  {EXAMPLES[command]}\n")
        wrong = message.partition("invalid choice: ")[2].split(" ")[0].strip("'\"")
        if wrong:
            close = difflib.get_close_matches(wrong, EXAMPLES, 1)
            hint = f" Did you mean: annolabel {close[0]}" if close else ""
            self.exit(
                2,
                f"annolabel: there is no command {wrong!r}.{hint}\nAll commands: annolabel --help\n",
            )
        self.exit(2, f"annolabel: {message}\nAll commands: annolabel --help\n")


def _parser() -> argparse.ArgumentParser:
    parser = _ArgumentParser(
        prog="annolabel",
        usage="annolabel COMMAND ...",
        description=HELP,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version="annolabel 0.6.0")
    group = parser.add_subparsers(dest="command", metavar="COMMAND", help=argparse.SUPPRESS)

    class Commands:
        """Give every command its description and example."""

        @staticmethod
        def add_parser(name: str, help: str) -> argparse.ArgumentParser:
            return group.add_parser(
                name,
                description=help + ".",
                epilog=f"example:\n  {EXAMPLES[name]}",
                formatter_class=argparse.RawDescriptionHelpFormatter,
            )

    commands = Commands
    demo = commands.add_parser("demo", "Label, check and review three sample pictures")
    demo.add_argument("output", nargs="?", default="annolabel-demo", help="New directory")
    demo.add_argument("--open", action="store_true", help="Open the review page in a browser")
    task = commands.add_parser(
        "task", "Start a labeling task: a view with exact pixels, a guide and a file to fill in"
    )
    task.add_argument("image", help="Image, or a folder of images")
    task.add_argument("--output", "-o", required=True, help="New directory for the task")
    task.add_argument("--instructions", help="Text file that says what to label")
    task.add_argument("--categories", help='JSON file with allowed object labels: ["car","person"]')
    task.add_argument(
        "--geometry",
        choices=["boxes", "polygons", "both", "lines"],
        default="both",
        help="What each object needs; both means a polygon, and its box is derived (default); "
        "lines are open curves, such as a liquid level",
    )
    task.add_argument(
        "--max-passes",
        type=int,
        choices=[1, 2],
        default=2,
        help="Allowed submissions per image (default 2)",
    )
    submit = commands.add_parser("submit", "Save labels for a task and draw them for review")
    submit.add_argument("task", help="task.json of one image, or tasks.json of a folder")
    submit.add_argument(
        "--file",
        required=True,
        help="JSON with classifications and objects, or - for stdin; for a folder: "
        '{"images": {"photo.jpg": {...}}}',
    )
    submit.add_argument(
        "--allow-empty", action="store_true", help="Allow a snapshot to remove all saved objects"
    )
    submit.add_argument("--replace-checked", action="store_true", help=REPLACE_CHECKED)
    status = commands.add_parser("task-status", "Get the latest task, view and next step again")
    status.add_argument("task", help="task.json of one image, or tasks.json of a folder")
    check = commands.add_parser(
        "check",
        "Find labels that are probably wrong: shifted or resized outlines, duplicates, "
        "misspelled names, odd sizes",
    )
    check.add_argument("source", help="Labeled image, or a folder")
    page = commands.add_parser(
        "page", "Make one HTML file to look at the labels and fix them by hand, without a server"
    )
    page.add_argument("source", help="Image or folder, labeled or not")
    page.add_argument("--output", "-o", help="HTML file; the default is NAME-labels.html here")
    page.add_argument("--open", action="store_true", help="Open the page in a browser")
    fix = commands.add_parser("fix", "Put the fixes saved by a review page into the labels")
    fix.add_argument("file", help="annolabel-fixes file from your downloads")
    plate = commands.add_parser("plate", "Make a picture with numbered objects and a key, to share")
    plate.add_argument("source", help="Labeled image, or a folder")
    plate.add_argument("--output", "-o", required=True, help="PNG, or a new directory for a folder")
    plate.add_argument("--title", help="Title of a single plate; the default is the filename")
    plate.add_argument("--force", action="store_true", help="Replace an existing PNG")
    prepare = commands.add_parser(
        "prepare", "Create agent views, task rules, schema, and an editable snapshot"
    )
    prepare.add_argument("image")
    prepare.add_argument(
        "--output", "-o", required=True, help="New directory for images and task packet"
    )
    prepare.add_argument("--instructions", help="Researcher instructions in a text file")
    prepare.add_argument(
        "--categories", help="JSON array of allowed object labels (scene classes are separate)"
    )
    prepare.add_argument(
        "--geometry", choices=["boxes", "polygons", "both", "lines"], default="both"
    )
    apply = commands.add_parser(
        "apply", "Atomically replace a complete annotation snapshot and create review views"
    )
    apply.add_argument("image")
    apply.add_argument(
        "--file",
        required=True,
        help="Complete batch JSON, or - for stdin; omitted objects are removed",
    )
    apply.add_argument(
        "--packet",
        help="Source-bound task packet; enforces categories/geometry and resolves view_id",
    )
    apply.add_argument(
        "--output", "-o", help="New review directory; defaults beside the batch file"
    )
    apply.add_argument("--replace-checked", action="store_true", help=REPLACE_CHECKED)
    review = commands.add_parser(
        "review", "Create padded original/annotated crop pages with original-coordinate rulers"
    )
    review.add_argument("image")
    review.add_argument("--output", "-o", required=True, help="New review directory")
    review.add_argument("--packet", help="Carry the prepared task rules forward")
    review.add_argument(
        "--regions", help="JSON array of {key, box:[x1,y1,x2,y2]} to inspect, even before labeling"
    )
    review.add_argument(
        "--per-page", type=int, default=2, help="Objects per paired review page (1..4)"
    )
    review.add_argument(
        "--padding",
        type=float,
        default=0.25,
        help="Surrounding context fraction (>0..2); minimum 16 pixels",
    )
    export = commands.add_parser("export", "Write a training dataset")
    export.add_argument("source", help="Labeled image, or a folder")
    export.add_argument("--output", "-o", required=True, help="New dataset directory")
    export.add_argument(
        "--format",
        choices=["coco", "yolo", "yolo-seg", "voc", "masks", "labelstudio"],
        default="coco",
        help="Dataset format (default coco); yolo has boxes, yolo-seg has polygons",
    )
    export.add_argument(
        "--document-root",
        default=".",
        help="Only for labelstudio: its LABEL_STUDIO_LOCAL_FILES_DOCUMENT_ROOT, with the images inside",
    )
    export.add_argument(
        "--val",
        type=float,
        metavar="SHARE",
        help="Hold out this share of the images for validation, for example 0.2",
    )
    export.add_argument(
        "--images",
        choices=["png", "original"],
        help="png encodes every image again (default for coco); original copies upright files",
    )
    export.add_argument(
        "--categories", help="Ordered JSON label list; reuse across exports for stable IDs"
    )
    for name, description in [
        ("info", "Read dimensions and current annotations"),
        ("label", "Add a whole-image classification"),
        ("box", "Add a bounding box in original pixel coordinates"),
        ("polygon", "Add a segmentation polygon in original pixel coordinates"),
        ("link", "Link existing box and polygon annotations into one object"),
        ("remove", "Remove an annotation by ID"),
        ("render", "Render a full-resolution annotated preview"),
        ("mask", "Export one polygon as a binary PNG mask"),
    ]:
        command = commands.add_parser(name, description)
        command.add_argument("image", help="Path to the source image")
        if name in {"label", "box", "polygon"}:
            command.add_argument("--label", required=True)
            command.add_argument(
                "--id", help="Replace this existing annotation instead of adding one"
            )
            command.add_argument("--note", help="Optional rationale or uncertainty note")
        if name in {"box", "polygon"}:
            command.add_argument(
                "--object-id", help="Attach to an existing object ID returned by a shape command"
            )
        if name == "link":
            command.add_argument(
                "--ids",
                nargs="+",
                required=True,
                help="Annotation IDs to link; first object ID is retained",
            )
        if name == "box":
            command.add_argument(
                "--xyxy", nargs=4, type=float, required=True, metavar=("X1", "Y1", "X2", "Y2")
            )
        if name == "polygon":
            points = command.add_mutually_exclusive_group(required=True)
            points.add_argument("--points", help="JSON array: [[x,y],[x,y],[x,y],...]")
            points.add_argument("--points-file", help="File containing the JSON point array")
        if name in {"remove", "mask"}:
            command.add_argument("--id", required=True, help="Existing annotation ID")
        if name in {"render", "mask"}:
            command.add_argument("--output", "-o", required=True, help="PNG output path")
            command.add_argument(
                "--force", action="store_true", help="Replace an existing output file"
            )
        if name == "render":
            command.add_argument(
                "--grid",
                type=int,
                default=0,
                metavar="PIXELS",
                help="Draw coordinate grid at this spacing (0 disables)",
            )
    return parser


def _payload(args: argparse.Namespace) -> str:
    from annolabel.core.inputs import parse_json, read_text
    from annolabel.modules.files import shown

    text = sys.stdin.read() if args.file == "-" else read_text(args.file, "--file")
    source = "--file - (stdin)" if args.file == "-" else f"--file {shown(args.file)}"
    parse_json(text, source)
    return text


def _recovery(args: argparse.Namespace) -> str:
    from annolabel.modules.files import quote

    image = quote(getattr(args, "image", getattr(args, "source", "IMAGE")))
    info = f"Run annolabel info {image}"
    return {
        "task": "Correct the named task input and retry annolabel task with a new --output directory.",
        "submit": 'Correct all listed fields in --file and retry the same task handle with a complete snapshot; use "classifications": [] when there are none.',
        "task-status": "Pass the task.json returned by annolabel task, submit, or task-status; restore any missing checkpoint files.",
        "prepare": "Correct the named input or rule and retry annolabel prepare with a new --output directory.",
        "apply": "Correct the complete snapshot in --file and retry; for a stale revision, run annolabel prepare IMAGE --output NEW_DIR and reconcile with its annotations.json.",
        "review": "Correct --regions, --packet, --per-page (1..4) or --padding (>0..2) as named, then retry with a new --output directory.",
        "export": "Correct the named source or --categories vocabulary, then retry annolabel export SOURCE --output NEW_DATASET; use a new output directory.",
        "demo": "Pass a new directory: annolabel demo NEW_DIR.",
        "check": "Pass a labeled image or a folder with labeled images.",
        "page": "Pass an image or a folder, and an --output path that ends with .html.",
        "fix": "Pass the annolabel-fixes file that the review page saved in your downloads folder.",
        "plate": "Pass a labeled image and a new .png --output path, or a folder and a new directory.",
        "info": "Check the image path and the named .labels.json sidecar; restore the original image or repair the sidecar before retrying annolabel info.",
        "label": f"{info} to read current annotations; pass a nonempty --label and an existing --id when replacing one.",
        "box": f"{info} for dimensions and IDs; correct --xyxy X1 Y1 X2 Y2 so 0 <= X1 < X2 <= width and 0 <= Y1 < Y2 <= height. Use an existing --id/--object-id when supplied.",
        "polygon": f"{info} for dimensions and IDs; correct --points or --points-file to a JSON array of at least three distinct boundary points inside the image; do not repeat the first point. Use an existing --id/--object-id when supplied.",
        "link": f"{info} and pass --ids with at least two distinct existing box/polygon annotation IDs sharing a label and enclosing geometry.",
        "remove": f"{info} and pass --id with the existing annotation ID to remove.",
        "render": "Pass a new .png --output path (or --force to replace a preview) and --grid >= 0; keep output separate from the source image and sidecar.",
        "mask": f"{info} and pass --id for an existing polygon; use a new .png --output path (or --force to replace a mask).",
    }[args.command]


def _failure(error: OSError | ValueError, args: argparse.Namespace | None) -> dict:
    from pydantic import ValidationError

    from annolabel.modules.files import shown
    from annolabel.modules.validation import InputError, validation_details
    from annolabel.services.images.base import UnreadableImage

    if isinstance(error, InputError):
        result = {"error": str(error), "code": error.code, "recovery": error.recovery}
        if error.details is not None:
            result["details"] = error.details
        return result
    if isinstance(error, UnreadableImage):
        code = "VALIDATION_ERROR" if "multi-frame" in error.reason else "IO_ERROR"
        return {"error": str(error), "code": code, "recovery": error.recovery}
    if isinstance(error, OSError) and error.errno in {errno.ENOSPC, getattr(errno, "EDQUOT", None)}:
        return {
            "error": "The disk is full.",
            "code": "IO_ERROR",
            "recovery": "Free some space and run the same command again. Labels saved before stay "
            "as they were; the unfinished output was removed.",
        }
    recovery = _recovery(args)
    source = getattr(args, "image", getattr(args, "source", getattr(args, "task", "input")))
    if isinstance(error, ValidationError):
        return {
            "error": f"Invalid {args.command} input for {shown(source)}.",
            "code": "VALIDATION_ERROR",
            "recovery": recovery,
            "details": validation_details(error),
        }
    if isinstance(error, FileExistsError):
        path = error.filename or getattr(args, "output", "output")
        return {
            "error": f"Output already exists: {shown(path)}.",
            "code": "OUTPUT_EXISTS",
            "recovery": "Pass a new --output path; use --force only when replacing an existing preview or mask.",
        }
    if isinstance(error, OSError):
        path = error.filename or source
        reason = error.strerror or (
            str(error) if error.errno is None else "file is unavailable or is not a readable image"
        )
        return {
            "error": f"Cannot access {shown(path)}: {reason}.",
            "code": "IO_ERROR",
            "recovery": f"Check that {shown(path)} exists and is readable/writable as needed. {recovery}",
        }
    return {
        "error": f"{args.command} for {shown(source)}: {error}",
        "code": "VALIDATION_ERROR",
        "recovery": recovery,
    }


def _run(args: argparse.Namespace) -> dict:
    """Run one command and return its answer."""
    command = args.command
    if command == "demo":
        from annolabel.core.demo import make_demo

        return make_demo(args.output, open_page=args.open)
    if command == "task":
        from annolabel.core.task import start_task

        return start_task(
            args.image,
            args.output,
            instructions=args.instructions,
            categories=args.categories,
            geometry=args.geometry,
            max_passes=args.max_passes,
        )
    if command == "submit":
        from annolabel.core.task import submit_task

        return submit_task(
            args.task,
            _payload(args),
            allow_empty=args.allow_empty,
            replace_checked=args.replace_checked,
        )
    if command == "task-status":
        from annolabel.core.task import task_status

        return task_status(args.task)
    if command == "check":
        from annolabel.core.check import check

        return check(args.source)
    if command == "page":
        from annolabel.core.page import make_page

        return make_page(args.source, args.output, open_page=args.open)
    if command == "fix":
        from annolabel.core.page import apply_fixes

        return apply_fixes(args.file)
    if command == "plate":
        from annolabel.core.plate import make_plates

        return make_plates(args.source, args.output, title=args.title, force=args.force)
    if command == "export":
        from annolabel.core.export import export_dataset

        return export_dataset(
            args.source,
            args.output,
            args.categories,
            format=args.format,
            val=args.val,
            keep_images=None if args.images is None else args.images == "original",
            document_root=args.document_root,
        )
    if command in {"prepare", "apply", "review"}:
        from annolabel.core.workflow import Workflow

        workflow = Workflow(args.image)
        if command == "prepare":
            return workflow.prepare(
                args.output,
                instructions=args.instructions,
                categories=args.categories,
                geometry=args.geometry,
            )
        if command == "apply":
            return workflow.apply(
                _payload(args),
                output=args.output or workflow.default_review_output(args.file),
                packet_path=args.packet,
                replace_checked=args.replace_checked,
            )
        return workflow.review(
            args.output,
            packet_path=args.packet,
            regions=args.regions,
            per_page=args.per_page,
            padding=args.padding,
        )
    return _run_single(args)


def _run_single(args: argparse.Namespace) -> dict:
    """Run one of the small commands that read or change a single annotation."""
    from annolabel.core.annolabel import AnnoLabel
    from annolabel.core.inputs import parse_json, read_text
    from annolabel.modules.files import shown

    kit = AnnoLabel(args.image)
    if args.command == "info":
        return kit.info()
    if args.command == "link":
        return kit.link(args.ids)
    if args.command == "remove":
        return kit.remove(args.id)
    if args.command in {"render", "mask"}:
        grid = getattr(args, "grid", 0)
        if grid < 0:
            raise ValueError("grid spacing must be nonnegative")
        return kit.export_image(
            args.output,
            grid=grid,
            annotation_id=args.id if args.command == "mask" else None,
            force=args.force,
        )
    points = []
    if args.command == "box":
        points = [args.xyxy[:2], args.xyxy[2:]]
    elif args.command == "polygon" and args.points_file:
        points = parse_json(
            read_text(args.points_file, "--points-file"), f"--points-file {shown(args.points_file)}"
        )
    elif args.command == "polygon":
        points = parse_json(args.points, "--points")
    return kit.annotate(
        args.command, args.label, points, args.id, args.note, getattr(args, "object_id", None)
    )


def _demo_text(result: dict) -> str:
    """Say in a terminal what the demo made and what to do now."""
    from pathlib import Path

    found = "\n".join(
        f"  {Path(row['image']).name}: {row['message']}" for row in result["findings"]
    )
    steps = "\n".join(f"  {step}" for step in result["next"])
    return (
        f"{result['about']}\n\nannolabel found these mistakes:\n{found}\n\n"
        f"The labels as a picture: {result['plate']}\n\nNow try:\n{steps}\n"
        "Not installed? Write uvx annolabel in place of annolabel."
    )


def main() -> None:
    """Run one operation; failures exit with status 2."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        # JSON is UTF-8, also in a Windows pipe.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = _parser()
    args = parser.parse_args()
    if args.command is None:
        parser.exit(2, HELP)
    try:
        result = _run(args)
    except (OSError, ValueError) as error:
        failure = _failure(error, args)
        indent = 2 if sys.stderr.isatty() else None
        print(json.dumps(failure, ensure_ascii=False, indent=indent), file=sys.stderr)
        raise SystemExit(2) from None
    except KeyboardInterrupt:
        print("Stopped. Labels saved before are safe; run the same command again.", file=sys.stderr)
        raise SystemExit(130) from None
    # Long lists go last, so a reply that a reader cuts off still has the next step.
    result = dict(
        sorted(result.items(), key=lambda kv: isinstance(kv[1], (dict, list)) and len(kv[1]) > 20)
    )
    if sys.stdout.isatty():
        # A person is reading; pipes and agents keep getting one line.
        if args.command == "demo":
            print(_demo_text(result))
            return
        print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))
        return
    # Agents read task answers often, so those stay on the fewest characters.
    compact = (",", ":") if args.command in {"task", "submit", "task-status"} else None
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, separators=compact))


if __name__ == "__main__":
    main()
