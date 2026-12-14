"""Reading a likely name and design from a file name. These are hints, never facts."""

import re
from dataclasses import dataclass
from pathlib import PurePosixPath

STANDARD = "Standard"
_DESIGNS = {
    "outline": "Outline",
    "outlined": "Outline",
    "filled": "Filled",
    "fill": "Filled",
    "solid": "Solid",
}
_SIZE = re.compile(r"^(\d+(px|dp|pt)|\d+x\d+(px)?|\d+x)$", re.I)
_NOISE = {"icon", "icons", "ic", "ico"}


@dataclass(frozen=True)
class NameHint:
    name: str
    design: str = STANDARD


def clean_path(path):
    """A tidy relative path for display and matching. Never used to store anything."""
    path = "".join(c for c in path.replace("\\", "/") if c.isprintable())
    parts = [part for part in path.split("/") if part not in ("", ".", "..")]
    return "/".join(parts)[-500:] or "unnamed"


def read_name(path):
    """ "icons/outline/ic_oilPressure-24px.svg" gives "Oil Pressure" and "Outline"."""
    path = PurePosixPath(clean_path(path))
    stem = re.sub(r"@\d+x$", "", path.stem)
    stem = re.sub(r"(?<=[a-z0-9])(?=[A-Z][a-z])", " ", stem)
    words = [w for w in re.split(r"[\W_]+", stem) if w]
    kept = [w for w in words if not _SIZE.match(w) and w.lower() not in _NOISE] or words
    design = STANDARD
    if len(kept) > 1 and kept[-1].lower() in _DESIGNS:
        design = _DESIGNS[kept.pop().lower()]
    else:
        for folder in reversed(path.parts[:-1]):
            if folder.lower() in _DESIGNS:
                design = _DESIGNS[folder.lower()]
                break
    name = " ".join(kept) or "Unnamed"
    return NameHint((name[0].upper() + name[1:])[:120], design)
