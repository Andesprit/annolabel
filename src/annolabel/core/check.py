"""Look for labels that are probably wrong, in one image or a folder."""

from collections import Counter
from pathlib import Path

from PIL import Image

from annolabel.core.annolabel import AnnoLabel
from annolabel.core.collection import largest, open_labeled
from annolabel.modules.checks import Finding, check_geometry, check_pixels, check_set
from annolabel.modules.files import quote, shown
from annolabel.modules.parallel import parallel
from annolabel.modules.plate import figures
from annolabel.modules.validation import InputError
from annolabel.schemas.annotations import Document


def find(kits: list[AnnoLabel]) -> list[list[Finding]]:
    """Run every check; findings come back in the order of the images."""

    def one(kit: AnnoLabel) -> list[Finding]:
        items = figures(kit.document)
        size = (kit.document.image.width, kit.document.image.height)
        found = check_geometry(items, size)
        if not any(f.code == "SHARES_NOT_PIXELS" for f in found):
            if sum(1 for f in items if f.polygon) >= 3:
                found = check_pixels(items, kit.image) + found
                kit.release()
        return found

    alone = parallel(one, kits, pixels=largest(kits))
    shared = check_set(
        [(figures(k.document), (k.document.image.width, k.document.image.height)) for k in kits]
    )
    return [a + b for a, b in zip(alone, shared)]


def quick_check(document: Document, image: Image.Image) -> list[dict]:
    """Check one new submission; the reply names at most eight findings."""
    items = figures(document)
    found = check_geometry(items, image.size)
    if not any(f.code == "SHARES_NOT_PIXELS" for f in found):
        found = check_pixels(items, image) + found
    found += check_set([(items, image.size)])[0]
    rows = [{key: describe(f)[key] for key in ("code", "message", "fix")} for f in found]
    if len(rows) > 8:
        more = len(rows) - 7
        rows = [
            *rows[:7],
            {
                "code": "MORE",
                "message": f"{more} more findings.",
                "fix": "Run annolabel check IMAGE.",
            },
        ]
    return rows


def describe(finding: Finding) -> dict:
    """Turn a finding into plain JSON."""
    result = {
        "code": finding.code,
        "message": finding.message,
        "fix": finding.fix,
        "objects": [f.key for f in finding.objects],
    }
    if finding.action:
        result["action"] = finding.action
    return result


def check(source: str) -> dict:
    """Check saved labels without changing them.

    :param source: Labeled image, or a folder of them.
    :returns: Findings with one suggested correction each.
    """
    kits = open_labeled(source)
    if len(kits) == 1 and not kits[0].sidecar.exists():
        image = quote(str(kits[0].path))
        raise InputError(
            "NO_ANNOTATIONS",
            f"{shown(kits[0].path)} has no labels to check yet.",
            f"Label it first: annolabel task {image} --output NEW_TASK, then annolabel submit.",
        )
    found = find(kits)
    rows = [
        {"image": str(kit.path), **describe(finding)}
        for kit, findings in zip(kits, found)
        for finding in findings
    ]
    path = str(Path(source).expanduser().resolve())
    objects = sum(len(figures(k.document)) for k in kits)
    return {
        "status": "attention" if rows else "clean",
        "images": len(kits),
        "objects": objects,
        "labels": dict(Counter(f.label for k in kits for f in figures(k.document)).most_common()),
        "counts": dict(Counter(row["code"] for row in rows).most_common()),
        "findings": rows,
        "next": (
            f"annolabel page {quote(path)} --output NEW_PAGE.html"
            if rows
            else f"annolabel export {quote(path)} --output NEW_DATASET"
        ),
    }
