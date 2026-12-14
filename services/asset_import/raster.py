"""Checking and describing PNG, JPEG, WebP and GIF files."""

import io
import warnings
from dataclasses import dataclass

from PIL import Image, ImageOps

from .errors import FileRejected

MAX_PIXELS = 40_000_000
FORMATS = {"PNG": "png", "JPEG": "jpeg", "WEBP": "webp", "GIF": "gif"}


@dataclass
class RasterDetails:
    format: str
    width: int
    height: int
    has_transparency: bool
    frames: int
    colours: list[str]
    thumbnail: bytes


def process(data, thumbnail_size):
    """Decode the whole picture, which is the only real proof that it is one."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data), formats=list(FORMATS)) as image:
                if image.width * image.height > MAX_PIXELS:
                    raise FileRejected(f"The picture has more than {MAX_PIXELS:,} pixels.")
                frames = getattr(image, "n_frames", 1)
                image.load()
                picture = ImageOps.exif_transpose(image).convert("RGBA")
                details = {"format": FORMATS[image.format], "frames": frames}
    except FileRejected:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as error:
        raise FileRejected(f"The picture has more than {MAX_PIXELS:,} pixels.") from error
    except Exception as error:  # Pillow raises many unrelated types for damaged files
        raise FileRejected("The picture is damaged and can't be read.") from error
    lowest_alpha = picture.getchannel("A").getextrema()[0]
    width, height = picture.size
    picture.thumbnail((thumbnail_size, thumbnail_size), Image.Resampling.LANCZOS)
    return RasterDetails(
        **details,
        width=width,
        height=height,
        has_transparency=lowest_alpha < 255,
        colours=_main_colours(picture),
        thumbnail=to_png(picture),
    )


def is_blank(png):
    """True if a rendered picture shows nothing at all."""
    with Image.open(io.BytesIO(png)) as image:
        return image.convert("RGBA").getchannel("A").getextrema()[1] == 0


def to_png(image):
    buffer = io.BytesIO()
    image.save(buffer, "PNG", optimize=True)
    return buffer.getvalue()


def _main_colours(picture, limit=5):
    """The most common solid colours, rounded so near-identical shades count together."""
    small = picture.copy()
    small.thumbnail((64, 64), Image.Resampling.NEAREST)
    counts = {}
    for count, (red, green, blue, alpha) in small.getcolors(maxcolors=64 * 64) or []:
        if alpha > 200:
            key = tuple(min(255, round(channel / 17) * 17) for channel in (red, green, blue))
            counts[key] = counts.get(key, 0) + count
    common = sorted(counts, key=counts.get, reverse=True)[:limit]
    return ["#{:02x}{:02x}{:02x}".format(*colour) for colour in common]
