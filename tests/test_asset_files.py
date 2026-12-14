"""Files as they arrive: what is recognised, cleaned, refused and drawn."""

import io
import zipfile

import pytest
from PIL import Image

from services.asset_import import archives, formats, svg
from services.asset_import.errors import FileRejected
from services.asset_import.names import clean_path, read_name

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"'


def make_svg(body="", attributes='viewBox="0 0 48 48"', before=""):
    return f"{before}<svg {NS} {attributes}>{body}</svg>".encode()


def picture(kind="PNG", size=(40, 20), colour=(229, 57, 53, 255)):
    buffer = io.BytesIO()
    mode = "RGB" if kind == "JPEG" else "RGBA"
    Image.new(mode, size, colour[: len(mode)]).save(buffer, kind)
    return buffer.getvalue()


# ---- describing ----


def test_svg_details():
    body = (
        '<path d="M4 4h40" stroke="#E53" stroke-width="2.5"/>'
        '<circle cx="9" cy="9" r="3" style="fill:#22A06B;stroke:currentColor"/>'
    )
    found = formats.inspect(make_svg(body))
    assert found.format == "svg"
    assert (found.width, found.height, found.view_box) == (48, 48, "0 0 48 48")
    assert found.details["colours"] == ["#22a06b", "#ee5533"]
    assert found.details["stroke_widths"] == ["2.5"]
    assert found.details["uses_current_colour"]
    assert not found.was_altered
    assert found.warnings == []
    assert Image.open(io.BytesIO(found.thumbnail)).size == (256, 256)


@pytest.mark.parametrize(
    ("attributes", "size"),
    [
        ('width="10mm" height="20mm"', (37.8, 75.59)),
        ('width="24" viewBox="0 0 48 24"', (24, 12)),
        ('width="100%" height="100%" viewBox="0,0,30,60"', (30, 60)),
        ("", (None, None)),
    ],
)
def test_svg_sizes(attributes, size):
    found = svg.process(make_svg('<rect width="5" height="5"/>', attributes))
    assert (found.width, found.height) == size


@pytest.mark.parametrize("kind", ["PNG", "JPEG", "WEBP", "GIF"])
def test_raster_details(kind):
    found = formats.inspect(picture(kind))
    assert found.format == kind.lower()
    assert (found.width, found.height) == (40, 20)
    assert found.thumbnail.startswith(b"\x89PNG")
    assert found.details["colours"][0].startswith(("#ee", "#dd"))


def test_transparency_is_detected():
    assert not formats.inspect(picture()).has_transparency
    assert formats.inspect(picture(colour=(0, 0, 0, 0))).has_transparency


def test_illustrator_files_keep_their_colours():
    """Illustrator puts colours in a <style> block and namespaces in entities."""
    data = (
        b'<?xml version="1.0"?><!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "x.dtd" '
        b'[<!ENTITY ns_svg "http://www.w3.org/2000/svg">]>'
        b'<svg xmlns="&ns_svg;" xmlns:i="http://ns.adobe.com/AdobeIllustrator/10.0/" '
        b'viewBox="0 0 10 10"><style type="text/css">.st0{fill:#E53935;} .st1{fill:url(#g);}'
        b'</style><i:pgf/><linearGradient id="g"><stop offset="0" stop-color="#fff"/>'
        b'</linearGradient><rect class="st0" width="10" height="10"/></svg>'
    )
    found = formats.inspect(data)
    assert "#e53935" in found.details["colours"]
    assert not found.was_altered
    with Image.open(io.BytesIO(found.thumbnail)) as image:
        assert image.convert("RGB").getpixel((128, 128)) == (229, 57, 53)


# ---- cleaning ----

ATTACKS = {
    "script": "<script>alert(1)</script>",
    "cdata script": "<script><![CDATA[alert(1)]]></script>",
    "event": '<rect width="9" height="9" onload="alert(1)"/>',
    "event case": '<rect width="9" height="9" oNcLiCk="alert(1)"/>',
    "foreign object": '<foreignObject><body xmlns="http://www.w3.org/1999/xhtml">'
    '<iframe src="https://evil.example"/></body></foreignObject>',
    "javascript link": '<a xlink:href="javascript:alert(1)"><rect width="9" height="9"/></a>',
    "outside use": '<use xlink:href="https://evil.example/x.svg#a"/>',
    "outside use plain": '<use href="https://evil.example/x.svg#a"/>',
    "outside image": '<image href="https://evil.example/track.png"/>',
    "data image": '<image href="data:image/svg+xml;base64,PHN2Zz4="/>',
    "css import": "<style>@import url(https://evil.example/x.css);</style>",
    "css url": "<style>.a{fill:url(https://evil.example/x)}</style>",
    "css escaped url": r"<style>.a{fill:\75rl(https://evil.example/x)}</style>",
    "css breakout": "<style>.a{fill:red}&lt;/style>&lt;script>alert(1)&lt;/script></style>",
    "style url": '<rect style="fill:url(\'https://evil.example/x\')" width="9" height="9"/>',
    "fill url": '<rect fill="url(https://evil.example/x)" width="9" height="9"/>',
    "animated link": '<a><set attributeName="href" to="javascript:alert(1)"/></a>',
    "xhtml script": '<h:script xmlns:h="http://www.w3.org/1999/xhtml">alert(1)</h:script>',
}


@pytest.mark.parametrize("attack", ATTACKS.values(), ids=ATTACKS.keys())
def test_active_content_is_removed(attack):
    clean = svg.process(make_svg(attack)).clean.decode().lower()
    for trace in ("script", "evil.example", "alert", "onload", "onclick", "iframe", "data:", "@i"):
        assert trace not in clean


def test_removals_are_reported_but_editor_data_is_not():
    assert formats.inspect(make_svg("<script/><image href='x'/>")).was_altered
    body = (
        '<metadata/><sodipodi:namedview xmlns:sodipodi="http://sodipodi.example"/>'
        '<rect data-name="Layer 1" width="9" height="9"/>'
    )
    assert not formats.inspect(make_svg(body)).was_altered


def test_cleaning_twice_changes_nothing():
    body = '<style>.a{fill:red}</style><g class="a"><text x="1">a<tspan>b</tspan>c</text></g>'
    once = svg.process(make_svg(body)).clean
    assert svg.process(once).clean == once
    assert b"a<tspan>b</tspan>c" in once


# ---- refusing ----


def entity_bomb():
    entities = '<!ENTITY a "aaaaaaaaaa">' + "".join(
        f'<!ENTITY {chr(98 + i)} "{f"&{chr(97 + i)};" * 10}">' for i in range(9)
    )
    return make_svg('<rect class="&j;"/>', before=f"<!DOCTYPE svg [{entities}]>")


def use_bomb(reference='<use xlink:href="#{}"/>'):
    layers = ['<rect id="i0" width="1" height="1"/>']
    layers += [f'<g id="i{n}">{reference.format(f"i{n - 1}") * 10}</g>' for n in range(1, 10)]
    return make_svg("".join(layers))


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"hello",
        b"<html><body/></html>",
        b"<svg><rect/></svg>",  # no namespace, so nothing would draw it
        make_svg("<g>")[:-8],
        picture()[:60],
        b"\x89PNG\r\n\x1a\n" + b"x" * 200,
        entity_bomb(),
        use_bomb(),
        use_bomb('<rect mask="url(#{})" width="1" height="1"/>'),
        make_svg('<g id="a"><use xlink:href="#a"/></g>'),
        make_svg("<g>" * 400 + "</g>" * 400),
    ],
    ids=[
        "empty",
        "text",
        "html",
        "no namespace",
        "cut svg",
        "cut png",
        "fake png",
        "entity bomb",
        "use bomb",
        "mask bomb",
        "loop",
        "deep nesting",
    ],
)
def test_unusable_files_are_refused(data):
    with pytest.raises(FileRejected):
        formats.inspect(data)


def test_bomb_hidden_in_a_stylesheet_is_refused():
    rules = "".join(f".c{n}{{mask:url(#i{n - 1})}}" for n in range(1, 10))
    layers = '<g id="i0"><rect width="1" height="1"/></g>' + "".join(
        f'<g id="i{n}">' + f'<rect class="c{n}" width="1" height="1"/>' * 10 + "</g>"
        for n in range(1, 10)
    )
    with pytest.raises(FileRejected, match="complex"):
        svg.process(make_svg(f"<style>{rules}</style>{layers}"))


def test_external_entity_is_never_read(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP-SECRET")
    doctype = f'<!DOCTYPE svg [<!ENTITY x SYSTEM "file://{secret}">]>'
    assert b"TOP-SECRET" not in svg.process(make_svg("<text>&x;</text>", before=doctype)).clean


def test_huge_picture_is_refused(monkeypatch):
    monkeypatch.setattr("services.asset_import.raster.MAX_PIXELS", 100)
    with pytest.raises(FileRejected, match="pixels"):
        formats.inspect(picture())


def test_blank_preview_is_flagged():
    assert "blank" in formats.inspect(make_svg("<g/>")).warnings[0]


# ---- names ----


@pytest.mark.parametrize(
    ("path", "name", "design"),
    [
        ("oil-pressure.svg", "Oil pressure", "Standard"),
        ("icons/outline/ic_oilPressure_24px.svg", "Oil Pressure", "Outline"),
        ("ABS.svg", "ABS", "Standard"),
        ("abs-warning-filled@2x.png", "Abs warning", "Filled"),
        ("gear_1.svg", "Gear 1", "Standard"),
        ("48x48/fuel.png", "Fuel", "Standard"),
        ("icon.svg", "Icon", "Standard"),
        ("outline.svg", "Outline", "Standard"),
        ("...svg", "Unnamed", "Standard"),
    ],
)
def test_names_from_paths(path, name, design):
    hint = read_name(path)
    assert (hint.name, hint.design) == (name, design)


def test_paths_are_made_harmless():
    assert clean_path("../../etc/passwd") == "etc/passwd"
    assert clean_path("C:\\icons\\a.svg") == "C:/icons/a.svg"
    assert clean_path("a\x00b\n.svg") == "ab.svg"
    assert clean_path("/") == "unnamed"


# ---- archives ----


def make_zip(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    buffer.seek(0)
    return buffer


def test_archive_skips_system_files():
    _, entries = archives.open_archive(
        make_zip({"a/b/x.svg": b"x", "__MACOSX/a/._x.svg": b"", "a/.DS_Store": b"", "a/": b""})
    )
    assert [entry.filename for entry in entries] == ["a/b/x.svg"]


def test_archive_limits(monkeypatch):
    with pytest.raises(FileRejected, match="damaged"):
        archives.open_archive(io.BytesIO(b"PK\x03\x04 nonsense"))
    monkeypatch.setattr(archives, "MAX_ENTRIES", 1)
    with pytest.raises(FileRejected, match="more than 1"):
        archives.open_archive(make_zip({"a": b"", "b": b""}))


def test_archive_entry_is_cut_off_at_the_limit_even_if_the_size_is_forged(monkeypatch):
    monkeypatch.setattr(archives, "MAX_FILE_BYTES", 1000)
    archive, entries = archives.open_archive(make_zip({"a.svg": b"0" * 50_000}))
    entries[0].file_size = 10
    with pytest.raises(FileRejected):
        archives.read_entry(archive, entries[0])
