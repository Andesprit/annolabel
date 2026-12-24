"""Image source contract consumed by annotation and export logic."""

from abc import ABC, abstractmethod
from pathlib import Path

from PIL import Image

from annolabel.schemas.annotations import ImageInfo


class UnreadableImage(OSError, ValueError):
    """A picture file that cannot be used, with the reason and a way out."""

    def __init__(self, path: Path, reason: str, recovery: str) -> None:
        super().__init__(f"Cannot read the picture {str(path)!r}: {reason}.")
        self.path, self.reason, self.recovery = path, reason, recovery


class ImageServiceBase(ABC):
    """Read a source image without altering its bytes or orientation metadata."""

    @abstractmethod
    def load(self, path: Path) -> tuple[Image.Image, ImageInfo]:
        """Load one image in its displayed orientation.

        :param path: Source image file.
        :returns: Oriented RGB pixels and source identity.
        """
        ...

    def identify(self, path: Path) -> ImageInfo:
        """Read the identity only; readers that can skip decoding should override this.

        :param path: Source image file.
        :returns: Source identity with oriented dimensions.
        """
        return self.load(path)[1]
