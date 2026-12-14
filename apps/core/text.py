"""Text normalisation shared by models, forms and (later) the matching engine."""

import re
import unicodedata

_SEPARATORS = re.compile(r"[\W_]+")


def normalise(value: str) -> str:
    """Reduce a label to lower-case words separated by single spaces.

    >>> normalise("  Low-Beam_HEADLAMP ")
    'low beam headlamp'
    """
    value = unicodedata.normalize("NFKC", value).casefold().replace("&", " and ")
    return _SEPARATORS.sub(" ", value).strip()
