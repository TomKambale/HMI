"""Reading a likely name and design from a file name. These are hints, never facts."""

import re
from dataclasses import dataclass
from pathlib import PurePosixPath

STANDARD = "Standard"
FAMILY_LENGTH = 500
_DESIGNS = {
    "outline": "Outline",
    "outlined": "Outline",
    "filled": "Filled",
    "fill": "Filled",
    "solid": "Solid",
}
# Only trusted as folder names: "fuel-line.svg" shows a fuel line.
_FOLDER_DESIGNS = _DESIGNS | {
    "line": "Line",
    "color": "Colour",
    "colour": "Colour",
    "colored": "Colour",
    "coloured": "Colour",
    "duotone": "Duotone",
}
# "48x48" is a size, "2x2" in "grid-2x2" is not.
_SIZE = re.compile(r"^(\d+(px|dp|pt)|\d{2,}x\d{2,}(px)?|\d+x)$", re.I)
_NOISE = {"icon", "icons", "ic", "ico"}
# Words in a folder's name that say nothing about which pack it is.
_PACK_NOISE = _NOISE | {"all", "svg", "svgs", "png", "pngs", "jpg", "jpeg", "webp", "gif"}


@dataclass(frozen=True)
class NameHint:
    name: str
    design: str = STANDARD


def clean_path(path):
    """A tidy relative path for display and matching. Never used to store anything."""
    path = "".join(c for c in path.replace("\\", "/") if c.isprintable())
    parts = [part for part in path.split("/") if part not in ("", ".", "..")]
    return "/".join(parts)[-500:] or "unnamed"


def _words(text):
    return [word for word in re.split(r"[\W_]+", text) if word]


def _read_stem(stem):
    """The words of a file name that say what it shows."""
    stem = re.sub(r"@\d+x$", "", stem)
    stem = re.sub(r"(?<=[a-z0-9])(?=[A-Z][a-z])", " ", stem)
    words = _words(stem)
    return [w for w in words if not _SIZE.match(w) and w.lower() not in _NOISE] or words


def _read_folder(folder):
    """The words that name the pack, and the design the folder's name ends in, if any."""
    words = [w for w in _words(folder.lower()) if w not in _PACK_NOISE and not _SIZE.match(w)]
    design = _FOLDER_DESIGNS.get(words[-1]) if words else None
    return (words[:-1] if design else words), design


def _folder_design(folders):
    """A folder that is only a design name, nearest first, then one that ends in one."""
    nearest = list(reversed(folders))
    for folder in nearest:
        if folder.lower() in _FOLDER_DESIGNS:
            return _FOLDER_DESIGNS[folder.lower()]
    return next((design for _, design in map(_read_folder, nearest) if design), None)


def _read(path):
    """(words naming the icon, its design if given, words naming each folder's pack)"""
    path = PurePosixPath(clean_path(path))
    folders = path.parts[:-1]
    words, design = _read_stem(path.stem), _folder_design(folders)
    ending = _DESIGNS.get(words[-1].lower()) if len(words) > 1 else None
    # In "line/area-solid.svg" the folder has given the design, so "solid" is part of the name.
    if ending and design in (None, ending):
        words, design = words[:-1], ending
    return words, design, [pack for pack, _ in map(_read_folder, folders) if pack]


def read_name(path):
    """ "icons/outline/ic_oilPressure-24px.svg" gives "Oil Pressure" and "Outline"."""
    words, design, _ = _read(path)
    name = " ".join(words) or "Unnamed"
    return NameHint((name[0].upper() + name[1:])[:120], design or STANDARD)


def family_key(path, job_id):
    """The same text for every design of one icon.

    "pack-all-svg/line/fuel.svg" and "pack-color-svg/fuel.svg" both give "pack/fuel". Where no
    folder names a pack, only files from the same upload can share a key, because two files
    called "search.svg" from different places needn't show the same thing.
    """
    words, _, packs = _read(path)
    parts = [" ".join(pack) for pack in packs] or [f"upload {job_id}"]
    # The end is kept when shortening, because it holds the icon's name.
    return "/".join([*parts, " ".join(words)]).lower()[-FAMILY_LENGTH:]
