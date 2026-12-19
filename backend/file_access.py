"""Which local files the API may hand out, and which ids may become part of a path.

These rules hold for every caller. Who is asking (this PC, a localhost page, a device
with the access token) is checked elsewhere, and never widens what is allowed here.
"""
import os
import re
from pathlib import Path
from typing import Any, Iterable, Optional, Tuple

from recall_sources import is_never_index

#: a folder, and the only paths below it that may be served
Rule = Tuple[Path, "re.Pattern[str]"]

# What would let an id leave its folder: a separator, a drive, a search pattern or only dots.
_NOT_AN_ID = re.compile(r"[\\/*?\[\]\x00-\x1f]|^[A-Za-z]:|^\.+$")


def is_plain_id(value: Any) -> bool:
    return isinstance(value, str) and 0 < len(value) <= 255 and not _NOT_AN_ID.search(value)


def rule(folder: Path, shape: str) -> Rule:
    return folder, re.compile(shape, re.I)


def servable_file(raw: Any, rules: Iterable[Rule]) -> Optional[Path]:
    """The real path behind ``raw`` if a rule allows it, else None. A link is judged by
    where it ends, so one inside an allowed folder cannot reach a file outside it."""
    # Judged as text first: only looking at a network path already contacts that computer.
    if not isinstance(raw, str) or "\x00" in raw or raw[:2].replace("/", "\\") == "\\\\":
        return None
    try:
        path = os.path.abspath(raw)
        if os.name == "nt" and ":" in os.path.splitdrive(path)[1]:
            return None  # an alternate stream, which would hide the real file type
        for folder, shape in rules:
            real_folder = Path(os.path.realpath(folder))
            if not any(Path(path).is_relative_to(f) for f in (os.path.abspath(folder), real_folder)):
                continue
            real = Path(os.path.realpath(path))
            if not real.is_relative_to(real_folder):
                continue
            inside = real.relative_to(real_folder)
            if shape.fullmatch(inside.as_posix()) and not is_never_index(inside) and real.is_file():
                return real
    except (OSError, ValueError):
        pass
    return None


def is_instruction_file(path: Path) -> bool:
    """False when something named like CLAUDE.md is a link to another kind of file."""
    real = Path(os.path.realpath(path))
    return (real.suffix.lower() in (".md", ".mdc") or real.name == ".cursorrules") and not is_never_index(real.name)
