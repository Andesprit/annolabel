"""The file a review page hands back, and the record of what a person checked."""

from typing import Literal

from pydantic import Field

from annolabel.schemas.workflow import ClassificationInput, ObjectInput, StrictModel


class Sample(StrictModel):
    """How the labels did that the page picked at random; `rest` says for which labels it counts."""

    looked: int = Field(ge=0)
    wrong: int = Field(ge=0)
    rest: str | None = None


class FixedImage(StrictModel):
    """One changed image as a complete snapshot, plus what the page started from."""

    image: str
    image_sha256: str
    base_revision: str
    # The labels when the page was made; needed to join them with later changes.
    start: str | None = None
    # Snapshots saved earlier from the same open page; they may already be applied.
    earlier: list[str] = Field(default_factory=list)
    classifications: list[ClassificationInput]
    objects: list[ObjectInput]
    # Keys of objects a person looked at and found right.
    right: list[str] = Field(default_factory=list)


class Fixes(StrictModel):
    """Corrections made by hand in a review page."""

    version: Literal[1] = 1
    kind: Literal["annolabel-fixes"]
    source: str | None = None
    sample: Sample | None = None
    images: list[FixedImage] = Field(min_length=1)


class Checked(StrictModel):
    """What a person confirmed, corrected or removed in one image. Kept beside the labels."""

    version: Literal[1] = 1
    image_sha256: str
    objects: list[ObjectInput] = Field(default_factory=list)
    removed: list[ObjectInput] = Field(default_factory=list)
    sample: Sample | None = None
