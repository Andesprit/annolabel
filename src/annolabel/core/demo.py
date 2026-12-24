"""A first try without any download: sample pictures, labels, mistakes and a review page."""

import json
import shutil
from pathlib import Path
from shlex import quote

from annolabel.core.check import check
from annolabel.core.page import make_page
from annolabel.core.plate import make_plates
from annolabel.core.task import start_task, submit_task
from annolabel.modules.files import write_text
from annolabel.modules.parallel import parallel
from annolabel.modules.sample import sample
from annolabel.modules.validation import InputError

GUIDE = "Trace every leaf, pebble and berry. Follow the visible edge.\n"


def _mistakes(name: str, objects: list[dict]) -> list[dict]:
    """Plant the mistakes that agents make most: a resized copy, a double and a misspelling."""
    if name == "table-2.jpg":
        return [
            {**o, "polygon": [[round(x * 0.62, 1), round(y * 0.62, 1)] for x, y in o["polygon"]]}
            for o in objects
        ]
    if name == "table-3.jpg":
        wrong = next(o for o in objects if o["label"] == "pebble")
        double = next(o for o in objects if o["label"] == "oak leaf")
        return [
            *({**o, "label": "peble"} if o is wrong else o for o in objects),
            {**double, "key": "extra"},
        ]
    return objects


def make_demo(output: str, *, open_page: bool = False) -> dict:
    """Walk the whole path on three drawn pictures and leave every file to look at.

    :param output: New directory.
    :param open_page: Whether to open the review page in the default browser.
    :returns: What was made, what the check found and what to do next.
    """
    root = Path(output).expanduser().absolute()
    try:
        root.mkdir(parents=True)
    except FileExistsError:
        raise InputError(
            "OUTPUT_EXISTS",
            f"{str(root)!r} already exists.",
            f"Pass a new directory: annolabel demo {quote(str(root) + '-2')}",
        ) from None
    try:
        photos = root / "photos"
        photos.mkdir()

        def draw(number: int) -> tuple[str, list[dict]]:
            picture, objects = sample(number)
            name = f"table-{number}.jpg"
            picture.save(photos / name, quality=92)
            return name, _mistakes(name, objects)

        labels = parallel(draw, range(1, 4))
        write_text(root / "what-to-label.txt", GUIDE)
        task = start_task(
            str(photos), str(root / "task"), instructions=str(root / "what-to-label.txt")
        )
        submission = {
            "images": {
                name: {"classifications": [{"label": "on paper"}], "objects": objects}
                for name, objects in labels
            }
        }
        write_text(Path(task["submission"]), json.dumps(submission, indent=2) + "\n")
        submit_task(task["index"], json.dumps(submission))
        plate = make_plates(
            str(photos / "table-1.jpg"), str(root / "plate.png"), title="Autumn table"
        )
        report = check(str(photos))
        page = make_page(str(photos), str(root / "labels.html"), open_page=open_page)
    except BaseException:
        shutil.rmtree(root)
        raise
    return {
        "status": "ready",
        "about": "Three drawn pictures were labeled, with mistakes planted in two of them.",
        "photos": str(photos),
        "plate": plate["plate"],
        "page": page["page"],
        "findings": report["findings"],
        "next": [
            f"Open {quote(page['page'])} in a browser and fix the labels it points at.",
            "Save there, then run the command that the page shows: annolabel fix FIXES_JSON",
            f"annolabel export {quote(str(photos))} --output {quote(str(root / 'dataset'))}",
            "annolabel task YOUR_PHOTOS --output work",
        ],
    }
