"""Identifying a file from its contents, never from its name.

To support another format, write a function that takes the bytes and returns an Inspection, and
add it to HANDLERS with a check that recognises the format.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field

from . import raster, svg
from .errors import FileRejected

logger = logging.getLogger(__name__)

THUMBNAIL_SIZE = 256
MAX_FILE_BYTES = 10 * 1024 * 1024


@dataclass
class Inspection:
    """Everything learned from a file."""

    format: str
    thumbnail: bytes | None
    width: float | None = None
    height: float | None = None
    view_box: str = ""
    has_transparency: bool | None = None
    details: dict = field(default_factory=dict)  # facts that only some formats have
    clean_svg: bytes | None = None
    was_altered: bool = False  # cleaning removed something that could matter
    warnings: list[str] = field(default_factory=list)


def _inspect_svg(data):
    found = svg.process(data)
    result = Inspection(
        format="svg",
        thumbnail=None,
        width=found.width,
        height=found.height,
        view_box=found.view_box,
        has_transparency=True,
        clean_svg=found.clean,
        was_altered=bool(found.removed),
        details={
            "colours": found.colours,
            "uses_current_colour": found.uses_current_colour,
            "stroke_widths": found.stroke_widths,
        },
    )
    if found.removed:
        result.warnings.append("Removed for safety: " + ", ".join(found.removed) + ".")
    try:
        thumbnail = svg.render(found.clean, THUMBNAIL_SIZE)
        if raster.is_blank(thumbnail):
            result.warnings.append("The preview is blank. Check the file before approving it.")
        result.thumbnail = thumbnail
    except Exception:  # CairoSVG raises many unrelated types for SVG it can't draw
        logger.warning("SVG preview failed", exc_info=True)
        result.warnings.append("No preview could be drawn. The original file is kept.")
    return result


def _inspect_raster(data):
    found = raster.process(data, THUMBNAIL_SIZE)
    result = Inspection(
        format=found.format,
        thumbnail=found.thumbnail,
        width=found.width,
        height=found.height,
        has_transparency=found.has_transparency,
        details={"colours": found.colours},
    )
    if found.frames > 1:
        result.details["frames"] = found.frames
        result.warnings.append(f"Animated, with {found.frames} frames. The preview shows one.")
    return result


def _starts_with(*signatures):
    return lambda data: data.startswith(signatures)


HANDLERS: list[tuple[Callable, Callable]] = [
    (_starts_with(b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a"), _inspect_raster),
    (lambda data: data[:4] == b"RIFF" and data[8:12] == b"WEBP", _inspect_raster),
    (svg.looks_like_svg, _inspect_svg),
]


def inspect(data):
    """Return an Inspection, or raise FileRejected with the reason."""
    if not data:
        raise FileRejected("The file is empty.")
    if len(data) > MAX_FILE_BYTES:
        raise FileRejected(f"The file is larger than {MAX_FILE_BYTES // 1024 // 1024} MB.")
    for recognises, handler in HANDLERS:
        if recognises(data):
            return handler(data)
    raise FileRejected("This isn't an SVG, PNG, JPEG, WebP or GIF file.")
