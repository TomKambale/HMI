"""Uploading: single files, batches, ZIPs, details files, and continuing after a stop."""

import io
import json
import zipfile

import pytest
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.assets.models import Asset, ImportItem, ImportJob
from apps.core.models import AuditLog
from apps.licensing.models import AssetSource
from apps.taxonomy.models import Tag, VehicleType
from services.asset_import import archives, formats, jobs
from tests.factories import ConceptFactory, LicenceFactory, UserFactory, verified_fields
from tests.test_asset_files import make_svg, picture
from tests.test_bulk_import import excel

pytestmark = pytest.mark.django_db
UPLOAD = "/library/upload/"
JSON = {"Accept": "application/json"}


def upload_file(name, data):
    return SimpleUploadedFile(name, data)


def icon(n=0):
    return make_svg(f'<path d="M{n} 4h40" stroke="#E53935"/>')


def make_zip(entries):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


@pytest.fixture
def send(client_for, editor):
    """send({name: bytes}, **details) uploads without JavaScript and returns the finished job."""

    def run(files, **details):
        response = client_for(editor).post(
            UPLOAD, {"files": [upload_file(n, d) for n, d in files.items()], **details}
        )
        assert response.status_code == 302, response.text
        job = ImportJob.objects.first()
        assert response["Location"] == job.get_absolute_url()
        assert job.status == "finished"
        return job

    return run


def outcomes(job):
    return {item.path: item.outcome for item in job.items.all()}


# ---- single files and batches ----


def test_single_upload_is_stored_and_described(send, editor, media):
    data = icon()
    job = send({"ic_abs-warning_24dp.svg": data})
    asset = Asset.objects.get()
    assert asset.name == "Abs warning"
    assert (asset.format, asset.view_box, asset.size) == ("svg", "0 0 48 48", len(data))
    assert (asset.status, asset.variant, asset.uploaded_by) == ("pending", None, editor)
    assert (media / asset.original.name).read_bytes() == data
    assert default_storage.exists(asset.cleaned.name) and default_storage.exists(
        asset.thumbnail.name
    )
    assert outcomes(job) == {"ic_abs-warning_24dp.svg": "added"}
    assert AuditLog.objects.filter(object_repr="Abs warning", action="create").exists()


def test_batch_with_shared_details(send):
    source = AssetSource.objects.create(name="Icon pack")
    licence = LicenceFactory(**verified_fields())
    tag, vehicle = Tag.objects.create(name="Outline"), VehicleType.objects.first()
    send(
        {"a.svg": icon(1), "b.png": picture()},
        source=source.pk,
        licence=licence.pk,
        tags=[tag.pk],
        vehicle_types=[vehicle.pk],
    )
    assert Asset.objects.count() == 2
    for asset in Asset.objects.all():
        assert asset.source == source
        assert list(asset.tags.all()) == [tag]
        assert list(asset.vehicle_types.all()) == [vehicle]
        # A verified licence says nothing yet about whether it covers this file.
        assert asset.licence_link.verification_status == "unverified"


def test_bad_files_are_reported_and_do_not_stop_the_rest(send):
    job = send(
        {
            "good.svg": icon(),
            "fake.png": b"not a picture",
            "broken.svg": b"<svg",
            "notes.txt": b"hello",
        }
    )
    assert outcomes(job) == {
        "good.svg": "added",
        "fake.png": "rejected",
        "broken.svg": "rejected",
        "notes.txt": "ignored",
    }
    assert all(i.message for i in job.items.exclude(outcome="added"))


def test_duplicates_never_replace_anything(send):
    send({"first.svg": icon()})
    before = Asset.objects.values().get()
    job = send({"second.svg": icon()})
    assert outcomes(job) == {"second.svg": "duplicate"}
    assert "First" in job.items.get().message
    assert Asset.objects.values().get() == before


def test_oversized_file_is_refused(send, monkeypatch):
    monkeypatch.setattr(formats, "MAX_FILE_BYTES", 10)
    assert outcomes(send({"big.svg": icon()})) == {"big.svg": "rejected"}


def test_scripted_svg_is_kept_but_only_the_clean_copy_is_shown(send, client_for, viewer):
    send({"x.svg": make_svg("<script>alert(1)</script><path d='M0 0h9' stroke='red'/>")})
    asset = Asset.objects.get()
    assert asset.was_altered and asset.warnings
    client = client_for(viewer)
    preview = client.get(reverse("assets:asset_preview", args=[asset.pk]))
    original = client.get(reverse("assets:asset_original", args=[asset.pk]))
    assert b"alert" not in preview.getvalue()
    assert preview["Content-Type"] == "image/svg+xml"
    assert b"alert" in original.getvalue()
    assert original["Content-Type"] == "application/octet-stream"
    assert original["Content-Disposition"] == 'attachment; filename="x.svg"'
    for response in (preview, original):
        assert "sandbox" in response["Content-Security-Policy"]
        assert response["X-Content-Type-Options"] == "nosniff"


def test_missing_file_is_a_404(send, client_for, viewer):
    send({"x.svg": icon()})
    asset = Asset.objects.get()
    default_storage.delete(asset.thumbnail.name)
    url = reverse("assets:asset_thumbnail", args=[asset.pk])
    assert client_for(viewer).get(url).status_code == 404


def test_form_needs_a_file(client_for, editor):
    response = client_for(editor).post(UPLOAD, {})
    assert response.status_code == 400
    assert "Choose at least one file" in response.text
    assert not ImportJob.objects.exists()


# ---- ZIP files ----


def test_zip_with_nested_folders(send, django_capture_on_commit_callbacks):
    inner = {"pack/brakes/abs.svg": icon(1), "pack/oil.svg": icon(2), "pack/readme.md": b"hi"}
    with django_capture_on_commit_callbacks(execute=True):
        job = send({"icons.zip": make_zip({**inner, "__MACOSX/pack/._abs.svg": b"junk"})})
    assert outcomes(job) == {
        "icons/pack/brakes/abs.svg": "added",
        "icons/pack/oil.svg": "added",
        "icons/pack/readme.md": "ignored",
    }
    assert not default_storage.listdir("import_archives")[1]


def test_zip_paths_cannot_escape(send, media):
    send({"evil.zip": make_zip({"../../../evil.svg": icon()})})
    asset = Asset.objects.get()
    assert ".." not in asset.original_name
    assert (media / asset.original.name).resolve().is_relative_to(media.resolve())


def test_damaged_and_empty_zips_are_rejected(send):
    good = make_zip({"a.svg": icon()})
    job = send({"damaged.zip": good[: len(good) // 2], "empty.zip": make_zip({"folder/": b""})})
    assert set(outcomes(job).values()) == {"rejected"}


# ---- details files ----


def test_details_file_fills_in_the_icons(send):
    concept = ConceptFactory(name="ABS warning")
    concept.aliases.create(name="ABS light")
    LicenceFactory(name="CC0", version="1.0")
    details = (
        "File,Name,Concept,Design,License,Notes\n"
        "abs.svg,ABS,abs LIGHT,Outline,cc0 1.0,From the pack\n"
        "nothing.svg,Nope,,,,\n"
        "oil.svg,Oil,Unknown thing,,,\n"
    )
    job = send(
        {"set.zip": make_zip({"d.csv": details, "svg/abs.svg": icon(1), "svg/oil.svg": icon(2)})}
    )
    asset = Asset.objects.get(name="ABS")
    assert (asset.concept, asset.variant.name, asset.notes) == (concept, "Outline", "From the pack")
    assert str(asset.licence_link.licence) == "CC0 1.0"
    assert asset.status == "pending"
    problems = {i.path: i.message for i in job.items.filter(outcome="rejected")}
    assert set(problems) == {"set/d.csv, row 3", "set/d.csv, row 4"}
    assert "No uploaded icon" in problems["set/d.csv, row 3"]
    assert "Unknown thing" in problems["set/d.csv, row 4"]
    assert Asset.objects.filter(name="Oil").count() == 1  # named after its file, not the bad row
    assert job.items.get(outcome="described").message == "Details applied to 1 of 3 icons."


@pytest.mark.parametrize(
    "content",
    [
        [{"file": "a.svg", "name": "Renamed"}],
        {"version": 2, "icons": [{"filename": "a.svg", "title": "Renamed"}]},
        {"a.svg": {"name": "Renamed"}},
    ],
)
def test_json_details(send, content):
    send({"a.svg": icon(), "details.json": json.dumps(content).encode()})
    assert Asset.objects.get().name == "Renamed"


def test_excel_details(send):
    send({"d.xlsx": excel(["File", "Name"], ["a.svg", "Renamed"]).read(), "a.svg": icon()})
    assert Asset.objects.get().name == "Renamed"


def test_unrelated_data_files_are_ignored(send):
    files = {"package.json": b'{"name": "pack"}', "t.csv": b"x,y\n1,2\n", "bad.json": b"{"}
    job = send({"a.svg": icon(), **files})
    assert outcomes(job)["package.json"] == outcomes(job)["t.csv"] == "ignored"
    assert Asset.objects.count() == 1


def test_details_never_change_icons_already_in_the_library(send):
    send({"a.svg": icon()})
    job = send({"copy.svg": icon(), "d.csv": b"File,Name\ncopy.svg,Changed\n"})
    assert Asset.objects.get().name == "A"
    assert "left alone" in job.items.get(outcome="rejected").message


def test_ambiguous_file_names_need_the_folder(send):
    pack = {"d.csv": b"File,Name\na.svg,Which\ntwo/a.svg,Second\n"}
    pack |= {"one/a.svg": icon(1), "two/a.svg": icon(2)}
    job = send({"p.zip": make_zip(pack)})
    assert Asset.objects.get(name="Second").original_name == "p/two/a.svg"
    assert "Several" in job.items.get(outcome="rejected").message


# ---- uploading in steps ----


def start(client, **details):
    response = client.post(UPLOAD, details, headers=JSON)
    assert response.status_code == 200
    return response.json()


def test_upload_by_script(client_for, editor):
    client = client_for(editor)
    urls = start(client, label="Stepwise")
    files = [upload_file("a.svg", icon(1)), upload_file("a.svg", icon(2))]
    sent = client.post(urls["files"], {"files": files, "paths": ["x/a.svg", "y/a.svg"]})
    assert sent.json() == {"received": 2}
    client.post(urls["files"], {"files": [upload_file("p.zip", make_zip({"b.svg": icon(3)}))]})
    assert client.post(urls["work"], headers=JSON).json() == {
        "done": 1,
        "total": 1,
        "finished": True,
    }
    names = set(Asset.objects.values_list("original_name", flat=True))
    assert names == {"x/a.svg", "y/a.svg", "p/b.svg"}
    late = client.post(urls["files"], {"files": [upload_file("late.svg", icon(4))]})
    assert late.status_code == 409
    assert "Stepwise" in client.get(urls["page"]).text


def test_invalid_details_are_returned_to_the_script(client_for, editor):
    response = client_for(editor).post(UPLOAD, {"source": "999"}, headers=JSON)
    assert response.status_code == 400
    assert "source" in response.json()["errors"]


def test_work_stops_at_its_time_limit_and_continues(client_for, editor):
    urls = start(client_for(editor))
    job = ImportJob.objects.get()
    pack = make_zip({f"{n}.svg": icon(n) for n in range(5)})
    jobs.add_upload(job, "p.zip", upload_file("p.zip", pack), editor)
    for done in range(1, 6):
        state = jobs.work(job.pk, editor, seconds=0.000001)
        # A step this short may end before starting a file, but never loses or repeats one.
        assert state["done"] <= done
    jobs.work_until_finished(job.pk, editor)
    assert Asset.objects.count() == 5
    assert ImportItem.objects.count() == 5
    assert urls["work"]


def test_crash_in_a_step_repeats_it_cleanly(client_for, editor, monkeypatch):
    start(client_for(editor))
    job = ImportJob.objects.get()
    pack = make_zip({f"{n}.svg": icon(n) for n in range(3)})
    jobs.add_upload(job, "p.zip", upload_file("p.zip", pack), editor)
    real, calls = archives.read_entry, []

    def fail_second_time(archive, entry):
        calls.append(entry)
        if len(calls) == 2:
            raise OSError("disk trouble")
        return real(archive, entry)

    monkeypatch.setattr(archives, "read_entry", fail_second_time)
    with pytest.raises(OSError):
        jobs.work(job.pk, editor)
    assert not Asset.objects.exists()
    jobs.work_until_finished(job.pk, editor)
    assert Asset.objects.count() == 3
    assert set(ImportItem.objects.values_list("outcome", flat=True)) == {"added"}


def test_only_the_uploader_can_continue_an_upload(client_for, editor, viewer):
    urls = start(client_for(editor))
    other = client_for(UserFactory(role="editor"))
    for url in (urls["files"], urls["work"]):
        assert other.post(url).status_code == 404
        assert client_for(viewer).post(url).status_code == 403
    assert "Finish it" in client_for(editor).get(urls["page"]).text
    assert "Finish it" not in other.get(urls["page"]).text


def test_viewers_cannot_upload(client_for, viewer):
    client = client_for(viewer)
    assert client.get(UPLOAD).status_code == 403
    assert client.post(UPLOAD, {"files": [upload_file("a.svg", icon())]}).status_code == 403
    assert not Asset.objects.exists()


def test_deleting_an_import_keeps_its_icons(send, client_for, admin):
    job = send({"a.svg": icon()})
    client_for(admin).post(reverse("assets:importjob_delete", args=[job.pk]))
    assert not ImportJob.objects.exists()
    assert Asset.objects.count() == 1
