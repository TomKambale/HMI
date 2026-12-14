"""Cleaning, describing and rendering SVG.

Cleaning copies only known-safe elements and attributes into a new document, so anything not
listed here is dropped, whether or not anyone has thought of it as an attack.
"""

import re
from dataclasses import dataclass, field

import cairosvg
import tinycss2
from lxml import etree

from .errors import FileRejected

SVG = "http://www.w3.org/2000/svg"
XLINK = "http://www.w3.org/1999/xlink"
XHTML = "http://www.w3.org/1999/xhtml"

MAX_ELEMENTS = 20_000
# Elements drawn once <use>, patterns, masks and so on are expanded. A small file can
# otherwise describe billions.
MAX_EXPANDED_ELEMENTS = 100_000

_ELEMENTS = set(
    """svg g defs symbol use title desc path rect circle ellipse line polyline polygon text tspan
    linearGradient radialGradient stop pattern clipPath mask marker style switch filter
    feGaussianBlur feOffset feBlend feFlood feComposite feMerge feMergeNode feColorMatrix
    feDropShadow""".split()
)
# Editor leftovers that don't affect the picture, so dropping them isn't worth reporting.
_SILENT = {"metadata"}

_PRESENTATION = set(
    """clip-path clip-rule color color-interpolation color-interpolation-filters display fill
    fill-opacity fill-rule filter flood-color flood-opacity font-family font-size font-style
    font-weight letter-spacing marker marker-end marker-mid marker-start mask mask-type
    mix-blend-mode opacity overflow paint-order shape-rendering stop-color stop-opacity stroke
    stroke-dasharray stroke-dashoffset stroke-linecap stroke-linejoin stroke-miterlimit
    stroke-opacity stroke-width text-anchor text-decoration transform transform-origin
    vector-effect visibility word-spacing isolation dominant-baseline""".split()
)
_ATTRIBUTES = _PRESENTATION | set(
    """id class style x y x1 y1 x2 y2 cx cy r rx ry fx fy fr width height d points viewBox
    preserveAspectRatio version offset gradientUnits gradientTransform spreadMethod patternUnits
    patternContentUnits patternTransform clipPathUnits maskUnits maskContentUnits markerUnits
    markerWidth markerHeight refX refY orient filterUnits primitiveUnits in in2 result
    stdDeviation dx dy mode operator k1 k2 k3 k4 type values rotate textLength lengthAdjust
    pathLength role aria-label aria-hidden""".split()
)
_COLOUR_PROPERTIES = {"fill", "stroke", "stop-color", "flood-color", "color"}

_LOCAL_REFERENCE = re.compile(r"""url\(\s*['"]?#([^'")\s]+)['"]?\s*\)""")
_SIMPLE_SELECTORS = re.compile(r"^\s*[.#][\w-]+(\s*,\s*[.#][\w-]+)*\s*$")
_LENGTH = re.compile(r"^\s*([0-9]*\.?[0-9]+(?:e[+-]?\d+)?)\s*(px|pt|pc|mm|cm|in)?\s*$", re.I)
_PIXELS = {"px": 1, "pt": 4 / 3, "pc": 16, "mm": 96 / 25.4, "cm": 96 / 2.54, "in": 96}


@dataclass
class SvgDetails:
    clean: bytes
    width: float | None
    height: float | None
    view_box: str
    colours: list[str]
    uses_current_colour: bool
    stroke_widths: list[str]
    # What was dropped that could matter: scripts, outside links, embedded pictures.
    removed: list[str] = field(default_factory=list)


def looks_like_svg(data):
    """A cheap check on the first part of the file; `process` does the real parsing."""
    head = data[:4096].lstrip(b"\xef\xbb\xbf \t\r\n")
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        head = data[:8192].decode("utf-16", "ignore").encode().lstrip()
    return head.startswith(b"<") and b"<svg" in head.lower() or b":svg" in head.lower()


def process(data):
    """Return SvgDetails, or raise FileRejected."""
    cleaner = _Cleaner()
    root = cleaner.run(_parse(data))
    width, height, view_box = _dimensions(root)
    return SvgDetails(
        clean=etree.tostring(root, xml_declaration=True, encoding="UTF-8"),
        width=width,
        height=height,
        view_box=view_box,
        colours=sorted(cleaner.colours)[:40],
        uses_current_colour=cleaner.current_colour,
        stroke_widths=sorted(cleaner.stroke_widths)[:20],
        removed=sorted(cleaner.removed),
    )


def render(clean, size):
    """PNG bytes of a cleaned SVG whose longer side is `size` pixels.

    CairoSVG refuses to load outside files unless told otherwise, and cleaning removed them.
    """
    root = _parse(clean)
    width, height, _ = _dimensions(root)
    width, height = width or 1, height or 1
    scale = size / max(width, height)
    return cairosvg.svg2png(
        bytestring=clean,
        output_width=max(1, round(width * scale)),
        output_height=max(1, round(height * scale)),
    )


def _parse(data):
    parser = etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        load_dtd=False,
        huge_tree=False,
        remove_comments=True,
        remove_pis=True,
    )
    try:
        root = etree.fromstring(data, parser)
    except (etree.XMLSyntaxError, ValueError) as error:
        raise FileRejected("The SVG is damaged and can't be read.") from error
    if root.tag != f"{{{SVG}}}svg":
        raise FileRejected("This XML file isn't an SVG picture.")
    return root


def _name(tag):
    """Split an lxml tag into (namespace, local name)."""
    return tag[1:].split("}", 1) if tag.startswith("{") else ("", tag)


class _Cleaner:
    def __init__(self):
        self.removed = set()
        self.colours = set()
        self.stroke_widths = set()
        self.current_colour = False
        self.count = 0
        self.style_references = {}  # ".class" or "#id": ids its rules point at

    def run(self, source):
        root = self._copy(source, None)
        self._check_expanded_size(root)
        return root

    def _copy(self, source, parent):
        self.count += 1
        if self.count > MAX_ELEMENTS:
            raise FileRejected(f"The SVG has more than {MAX_ELEMENTS:,} elements.")
        tag = source.tag
        if parent is None:
            element = etree.Element(tag, nsmap={None: SVG, "xlink": XLINK})
        else:
            element = etree.SubElement(parent, tag)
        local = _name(tag)[1]
        for name, value in source.attrib.items():
            self._copy_attribute(element, name, value)
        if local == "style":
            element.text = self._clean_stylesheet("".join(source.itertext(tag=None) or []))
            return element
        if local in {"text", "tspan", "title", "desc"}:
            element.text = source.text
        for child in source:
            if not isinstance(child.tag, str):  # an unexpanded entity
                continue
            namespace, child_name = _name(child.tag)
            if namespace == SVG and child_name == "a":
                # Keep what a link contains, without the link.
                child.tag = f"{{{SVG}}}g"
                child_name = "g"
            if namespace == SVG and child_name in _ELEMENTS:
                copied = self._copy(child, element)
                if local in {"text", "tspan"}:
                    copied.tail = child.tail
            elif namespace in (SVG, XHTML, "") and child_name not in _SILENT:
                self.removed.add(f"<{child_name[:40]}>")
        return element

    def _copy_attribute(self, element, name, value):
        namespace, local = _name(name)
        if local == "href" and namespace in ("", XLINK):
            if value.strip().startswith("#"):
                element.set(f"{{{XLINK}}}href", value.strip())
            elif _name(element.tag)[1] != "g":  # links were already turned into groups
                self.removed.add("outside link")
            return
        if namespace:
            return
        if local.lower().startswith("on"):
            self.removed.add(f"{local[:40]} script")
        elif local == "style":
            if cleaned := self._clean_declarations(value):
                element.set("style", cleaned)
        elif local in _ATTRIBUTES:
            if self._is_safe_value(value):
                element.set(local, value)
                self._note(local, value)

    def _is_safe_value(self, value):
        if "url(" in value.lower() and _LOCAL_REFERENCE.sub("", value).lower().count("url("):
            self.removed.add("outside link")
            return False
        return True

    def _clean_declarations(self, text, selectors=()):
        kept = []
        for item in tinycss2.parse_declaration_list(text, skip_comments=True, skip_whitespace=True):
            if item.type != "declaration" or item.lower_name not in _PRESENTATION:
                continue
            value = tinycss2.serialize(item.value).strip()
            # Escapes can disguise what a value says, and no drawing program needs them here.
            if "\\" in value or "{" in value or "<" in value or not self._is_safe_value(value):
                continue
            references = _LOCAL_REFERENCE.findall(value)
            if references and selectors == ("*complex*",):
                continue
            for selector in selectors:
                self.style_references.setdefault(selector, []).extend(references)
            self._note(item.lower_name, value)
            kept.append(f"{item.lower_name}:{value}")
        return ";".join(kept)

    def _clean_stylesheet(self, text):
        rules = []
        for rule in tinycss2.parse_stylesheet(text, skip_comments=True, skip_whitespace=True):
            if rule.type == "at-rule":
                self.removed.add(f"@{rule.lower_at_keyword[:40]} rule")
            if rule.type != "qualified-rule":
                continue
            selector = tinycss2.serialize(rule.prelude).strip()
            if re.search(r"[\\<{}@]", selector):
                continue
            # Only simple selectors may point at other elements, so the cost can be counted.
            simple = _SIMPLE_SELECTORS.match(selector)
            names = tuple(s.strip() for s in selector.split(",")) if simple else ("*complex*",)
            if cleaned := self._clean_declarations(tinycss2.serialize(rule.content), names):
                rules.append(f"{selector}{{{cleaned}}}")
        return "\n".join(rules)

    def _note(self, name, value):
        value = value.strip()
        lowered = value.lower().removesuffix("!important").strip()
        if name in _COLOUR_PROPERTIES:
            if lowered == "currentcolor":
                self.current_colour = True
            elif lowered not in {"none", "inherit", "transparent", ""} and "url(" not in lowered:
                self.colours.add(_colour(lowered)[:40])
        elif name == "stroke-width":
            self.stroke_widths.add(lowered[:20])

    def _check_expanded_size(self, root):
        """Refuse pictures that multiply through references, or that refer to themselves."""
        by_id = {}
        for element in root.iter():
            by_id.setdefault(element.get("id"), element)
        by_id.pop(None, None)
        totals, in_progress = {}, set()

        def total(element):
            if element in totals:
                return totals[element]
            if element in in_progress:
                raise FileRejected("The SVG refers to itself in a loop.")
            in_progress.add(element)
            amount = 1 + sum(total(child) for child in element)
            for reference in self._references(element):
                target = by_id.get(reference)
                if target is not None:
                    amount += total(target)
            in_progress.discard(element)
            if amount > MAX_EXPANDED_ELEMENTS:
                raise FileRejected("The SVG is too complex to draw safely.")
            totals[element] = amount
            return amount

        try:
            total(root)
        except RecursionError as error:
            raise FileRejected("The SVG is nested too deeply.") from error

    def _references(self, element):
        for name, value in element.attrib.items():
            if name == f"{{{XLINK}}}href":
                yield value[1:]
            elif "url(" in value.lower():
                yield from _LOCAL_REFERENCE.findall(value)
        for name in element.get("class", "").split():
            yield from self.style_references.get(f".{name}", ())
        if element.get("id"):
            yield from self.style_references.get(f"#{element.get('id')}", ())


def _colour(value):
    if re.fullmatch(r"#[0-9a-f]{3}", value):
        return "#" + "".join(character * 2 for character in value[1:])
    return value


def _length(value):
    match = _LENGTH.match(value or "")
    if not match:
        return None
    return round(float(match[1]) * _PIXELS[(match[2] or "px").lower()], 2) or None


def _dimensions(root):
    """(width, height, viewBox), falling back to the viewBox for a missing size."""
    view_box = " ".join(re.split(r"[\s,]+", root.get("viewBox", "").strip()))[:100]
    width, height = _length(root.get("width")), _length(root.get("height"))
    parts = view_box.split(" ")
    if len(parts) == 4:
        box_width, box_height = _length(parts[2]), _length(parts[3])
        if box_width and box_height:
            if width and not height:
                height = round(width * box_height / box_width, 2)
            elif height and not width:
                width = round(height * box_width / box_height, 2)
            elif not width and not height:
                width, height = box_width, box_height
    return width, height, view_box
