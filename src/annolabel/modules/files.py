"""Small file helpers shared by every reader and writer. Text is always UTF-8."""

import errno
import json
import locale
import os
import shlex
import tempfile
from functools import lru_cache
from pathlib import Path


def decode(data: bytes) -> str:
    """Decode UTF-8, tolerating byte order marks and files older versions wrote on Windows."""
    if data[:2] in {b"\xff\xfe", b"\xfe\xff"}:
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        # Version 0.5.1 and older wrote text in the computer's own encoding.
        encoding = locale.getpreferredencoding(False)
        if encoding.lower().replace("-", "") == "utf8":
            raise
        return data.decode(encoding)


def shown(path: object) -> str:
    """Quote a path for a message, with single backslashes so it can be copied on Windows."""
    return repr(str(path)).replace("\\\\", "\\")


def quote(text: str) -> str:
    """Quote one argument of a command that a person or an agent runs next."""
    # The Windows command prompt knows only double quotes, and no file name can hold one.
    return f'"{text}"' if os.name == "nt" else shlex.quote(text)


def write_text(path: Path, text: str) -> None:
    """Write UTF-8 text with the same bytes on every system."""
    path.write_bytes(text.encode())


def write_json(path: Path, data: object) -> None:
    """Write readable JSON; labels keep their own letters."""
    write_text(path, json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n")


@lru_cache(maxsize=1)
def _mask() -> int:
    mask = os.umask(0o022)
    os.umask(mask)
    return mask


def shared_mode(directory: bool = False) -> int:
    """Return normal permissions; temporary files are private until published."""
    return (0o777 if directory else 0o666) & ~_mask()


def write_whole(path: Path, *data: bytes, replace: bool = True) -> None:
    """Write a file completely or not at all, also when the disk fills up.

    :param path: Destination.
    :param data: Contents, in one or more pieces.
    :param replace: Whether an existing file may be replaced; otherwise it is an error.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".annolabel-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.writelines(data)
        os.chmod(temporary, shared_mode())
        if not replace and path.exists():
            raise FileExistsError(errno.EEXIST, "File exists", str(path))
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def publish(temporary: Path, destination: Path) -> None:
    """Rename a finished staging directory and give it normal permissions."""
    os.chmod(temporary, shared_mode(directory=True))
    os.rename(temporary, destination)
