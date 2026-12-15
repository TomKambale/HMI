"""Requirement lists: reading, mapping columns, previewing, saving and editing."""

import json

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.urls import reverse

from apps.core.models import AuditLog
from apps.requirements.models import ProjectRequirement, RequirementImport
from apps.taxonomy.models import Category, VehicleType
from services.requirements import checks, imports, tables
from services.spreadsheets import SpreadsheetError
from tests.factories import ProjectFactory, RequirementFactory, UserFactory
from tests.test_bulk_import import excel

pytestmark = pytest.mark.django_db

SPEC_LIST = [  # the example in section 6 of the specification
    ["Requirement ID", "Required Icon", "Category", "Vehicle Type", "Notes"],
    ["REQ-001", "Check Engine", "Engine", "Motorcycle", "Engine fault"],
    ["REQ-002", "Oil Pressure", "Engine", "Motorcycle", "Low oil pressure"],
    ["REQ-003", "ABS Warning", "Brakes", "Motorcycle", "ABS fault"],
    ["REQ-004", "Neutral Indicator", "Transmission", "Motorcycle", "Gear position"],
    ["REQ-005", "Side Stand", "Motorcycle", "Motorcycle", "Side stand status"],
    ["REQ-006", "High Beam", "Lighting", "Motorcycle", "Headlight status"],
    ["REQ-007", "Low Fuel", "Fuel", "Motorcycle", "Fuel reserve"],
    ["REQ-008", "Coolant Temperature", "Engine", "Motorcycle", "Overheating"],
    ["REQ-009", "Battery Warning", "Electrical", "Motorcycle", "Charging fault"],
    ["REQ-010", "Traction Control", "Safety", "Motorcycle", "Traction control status"],
]


def as_csv(rows, delimiter=","):
    return "\n".join(delimiter.join(row) for row in rows).encode()


@pytest.fixture
def project(db):
    return ProjectFactory()


@pytest.fixture
def client(client_for, editor):
    return client_for(editor)


@pytest.fixture
def upload(client, project):
    """upload(name, data, **settings) reads a list and returns the open import."""

    def run(name, data, **settings):
        file = SimpleUploadedFile(name, data)
        response = client.post(reverse("requirements:upload", args=[project.pk]), {"file": file})
        assert response.status_code == 302, response.context["form"].errors
        found = RequirementImport.objects.first()
        assert response["Location"] == found.get_absolute_url()
        if settings:
            current = {
                "heading_row": found.heading_row,
                "columns": found.columns,
                "update_existing": False,
            }
            imports.change_settings(found, **{**current, **settings})
        return found

    return run


@pytest.fixture
def save(client):
    def run(upload):
        url = reverse("requirements:import_save", args=[upload.pk])
        client.post(url, {"revision": upload.revision})
        upload.refresh_from_db()
        assert upload.status == "finished"
        return upload

    return run


def outcomes(upload):
    return [str(row.outcome) for row in imports.plan(upload).rows]


# ---- every format ----


def example_files():
    objects = [dict(zip(SPEC_LIST[0], row, strict=True)) for row in SPEC_LIST[1:]]
    return {
        "list.xlsx": excel(*SPEC_LIST).read(),
        "list.csv": as_csv(SPEC_LIST),
        "semicolons.csv": as_csv(SPEC_LIST, ";"),
        "tabs.txt": as_csv(SPEC_LIST, "\t"),
        "unicode.txt": as_csv(SPEC_LIST, "\t").decode().encode("utf-16"),
        "list.json": json.dumps(objects).encode(),
        "wrapped.json": json.dumps({"version": 1, "requirements": objects}).encode(),
    }


@pytest.mark.parametrize("name", example_files())
def test_the_specification_example_imports_in_every_format(upload, save, project, name):
    result = save(upload(name, example_files()[name]))
    assert (result.added, result.rejected) == (10, 0)
    saved = list(project.requirements.select_related("category", "vehicle_type"))
    assert [r.name for r in saved] == [row[1] for row in SPEC_LIST[1:]]  # in list order
    abs_warning = saved[2]
    assert (abs_warning.identifier, abs_warning.notes) == ("REQ-003", "ABS fault")
    assert abs_warning.category.name == "Braking system"
    assert abs_warning.category_as_written == "Brakes"
    assert {r.vehicle_type.name for r in saved} == {"Motorcycle"}
    assert not any(r.issues for r in saved)


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("names.txt", b"Check engine\n\n  ABS warning  \nHigh beam\n"),
        ("bullets.txt", "- Check engine\n• ABS warning\n3. High beam".encode()),
        ("heading.txt", b"Required icon\nCheck engine\nABS warning\nHigh beam"),
        ("names.csv", b"Check engine\nABS warning\nHigh beam\n"),
        ("names.json", b'["Check engine", "ABS warning", "High beam"]'),
        ("inside.json", b'{"icons": ["Check engine", "ABS warning", "High beam"]}'),
    ],
)
def test_a_list_of_names_is_enough(upload, save, project, name, data):
    save(upload(name, data))
    names = list(project.requirements.values_list("name", flat=True))
    assert names == ["Check engine", "ABS warning", "High beam"]


def test_json_keyed_by_id(upload, save, project):
    save(upload("x.json", b'{"REQ-1": {"icon": "ABS"}, "REQ-2": {"icon": "Horn"}}'))
    assert set(project.requirements.values_list("identifier", "name")) == {
        ("REQ-1", "ABS"),
        ("REQ-2", "Horn"),
    }


def test_pasted_cells(client, project):
    url = reverse("requirements:upload", args=[project.pk])
    client.post(url, {"pasted": "ID\tIcon\nA1\tABS\nA2\tHorn"})
    upload = RequirementImport.objects.get()
    assert (upload.file_name, upload.columns) == ("Pasted list", {"identifier": 0, "name": 1})


@pytest.mark.parametrize(
    ("name", "data", "message"),
    [
        ("a.pdf", b"%PDF", "Upload an Excel"),
        ("a.xls", b"old", "Save it as .xlsx"),
        ("a.xlsx", b"not excel", "Excel"),
        ("a.json", b"{", "damaged"),
        ("a.json", b"[]", "nothing to read"),
        ("a.csv", b"\n\n", "nothing to read"),
        ("a.txt", b"x\n" * (tables.MAX_ROWS + 2), "more than 2,000 rows"),
        ("a.csv", b"a" + b"," * 60, "columns"),
    ],
)
def test_unusable_files_are_explained(client, project, name, data, message):
    url = reverse("requirements:upload", args=[project.pk])
    response = client.post(url, {"file": SimpleUploadedFile(name, data)})
    assert response.status_code == 200
    assert message in response.text
    assert not RequirementImport.objects.exists()


def test_upload_needs_exactly_one_source(client, project):
    url = reverse("requirements:upload", args=[project.pk])
    assert "one of the two" in client.post(url, {}).text
    both = {"file": SimpleUploadedFile("a.txt", b"ABS"), "pasted": "ABS"}
    assert "one of the two" in client.post(url, both).text


def test_characters_the_database_cannot_hold_are_dropped(upload, save, project):
    save(upload("a.txt", b"AB\x00S\nHorn"))
    save(upload("a.json", b'["Lamp \\ud800 x", "Bell \\u0000"]'))
    assert set(project.requirements.values_list("name", flat=True)) == {
        "ABS",
        "Horn",
        "Lamp x",
        "Bell",
    }


# ---- columns ----


def test_headings_below_a_title_are_found(upload):
    rows = [["Cluster requirements, issue 3"], ["Draft"], *SPEC_LIST]
    found = upload("a.xlsx", excel(*rows).read())
    assert found.heading_row == 2
    assert outcomes(found) == ["created"] * 10


def test_unknown_headings_are_mapped_by_hand(client, upload, save, project):
    found = upload("a.csv", "Kennung,Symbol­bild,System\nA1,ABS,Brakes\n".encode())
    assert "name" not in found.columns
    page = client.get(found.get_absolute_url())
    assert "Choose the column that holds the icon names" in page.text
    assert "B: Symbol" in page.text
    client.post(
        found.get_absolute_url(),
        {"heading_row": "0", "column_identifier": "0", "column_name": "1", "column_category": "2"},
    )
    found.refresh_from_db()
    save(found)
    requirement = project.requirements.get()
    assert (requirement.identifier, requirement.name) == ("A1", "ABS")
    assert requirement.category.name == "Braking system"


def test_a_list_without_headings(client, upload):
    found = upload("a.csv", b"REQ-1,ABS\nREQ-2,Horn\n")
    assert found.heading_row is None
    response = client.post(
        found.get_absolute_url(),
        {"column_identifier": "0", "column_name": "1"},
        headers={"HX-Request": "true"},
    )
    assert [row.requirement.name for row in response.context["plan"].rows] == ["ABS", "Horn"]
    assert "<html" not in response.text
    assert not ProjectRequirement.objects.exists()


def test_one_column_cannot_be_used_twice(client, upload):
    found = upload("a.csv", as_csv(SPEC_LIST))
    data = {"heading_row": "0", "column_name": "1", "column_notes": "1"}
    response = client.post(found.get_absolute_url(), data)
    assert "already used for Required icon" in response.text
    assert RequirementImport.objects.get().revision == found.revision


def test_choosing_another_heading_row_maps_the_columns_again(upload):
    found = upload("a.csv", as_csv([["One", "Two"], ["Icon", "Notes"], ["ABS", "x"]]))
    imports.change_settings(found, heading_row=None, columns={}, update_existing=False)
    imports.change_settings(found, heading_row=1, columns={}, update_existing=False)
    assert found.columns == {"name": 0, "notes": 1}


# ---- what each row does ----


def test_rows_with_problems_are_left_out_and_explained(upload, save, project):
    rows = [
        ["ID", "Icon"],
        ["1", "ABS"],
        ["2", ""],
        ["1", "Horn"],
        ["", "abs"],
        ["3", "x" * 201],
        ["4", "???"],
        ["5", "ABS"],
    ]
    found = upload("a.csv", as_csv(rows))
    assert outcomes(found) == ["created", "error", "error", "error", "error", "error", "created"]
    result = save(found)
    assert (result.added, result.rejected) == (2, 5)
    reasons = {number: messages[0] for number, _, messages in result.problems}
    assert reasons[3] == "There is no icon name."
    assert reasons[4] == "Row 2 has the same requirement ID."
    assert "Row 2 has the same name" in reasons[5]
    assert project.requirements.count() == 2


def test_uploading_the_same_list_again_changes_nothing(upload, save, project):
    save(upload("a.csv", as_csv(SPEC_LIST)))
    before = list(project.requirements.values())
    again = upload("a.csv", as_csv(SPEC_LIST))
    assert set(outcomes(again)) == {"skipped"}
    updating = upload("a.csv", as_csv(SPEC_LIST), update_existing=True)
    assert set(outcomes(updating)) == {"unchanged"}
    save(again)
    save(updating)
    assert list(project.requirements.values()) == before


def test_updating_changes_only_what_the_list_says(upload, save, project):
    category = Category.objects.get(name="Fuel system")
    kept = RequirementFactory(
        project=project, identifier="REQ-1", name="Old name", category=category, notes="Keep"
    )
    found = upload("a.csv", b"ID,Icon,Category,Notes\nreq 1,New name,,\n", update_existing=True)
    assert imports.plan(found).rows[0].changes == {
        "Requirement ID": ["REQ-1", "req 1"],
        "Required icon": ["Old name", "New name"],
    }
    save(found)
    kept.refresh_from_db()
    assert (kept.name, kept.normalised_name, kept.category, kept.notes) == (
        "New name",
        "new name",
        category,
        "Keep",
    )
    entry = AuditLog.objects.get(object_id=kept.pk, action="update")
    assert entry.changes["Imported from"] == [None, "a.csv"]


def test_a_requirement_can_gain_its_id_later(upload, save, project):
    save(upload("a.txt", b"ABS\nHorn"))
    save(upload("b.csv", b"ID,Icon\nR1,abs\n", update_existing=True))
    assert project.requirements.count() == 2
    assert project.requirements.get(identifier="R1").normalised_name == "abs"


def test_a_name_used_twice_needs_the_id(upload, project):
    RequirementFactory.create_batch(2, project=project, name="ABS")
    found = upload("a.txt", b"ABS")
    assert "Add the ID" in imports.plan(found).rows[0].errors[0]


def test_unknown_categories_are_kept_as_written_and_flagged(upload, save, project):
    result = save(upload("a.csv", b"Icon,Category,Vehicle type\nABS,Bremsen,Hovercraft\n"))
    requirement = project.requirements.get()
    assert result.added == 1
    assert (requirement.category, requirement.category_as_written) == (None, "Bremsen")
    assert requirement.issues == ["category", "vehicle_type"]
    assert "It said “Bremsen”." in requirement.issue_messages[0]


def test_an_unknown_category_never_replaces_a_chosen_one(upload, save, project):
    category = Category.objects.first()
    RequirementFactory(project=project, name="ABS", category=category)
    found = upload("a.csv", b"Icon,Category\nABS,Bremsen\n", update_existing=True)
    row = imports.plan(found).rows[0]
    assert (str(row.outcome), row.requirement.category) == ("unchanged", category)
    assert "was kept" in row.warnings[0]


@pytest.mark.parametrize(
    ("name", "issues"),
    [
        ("ABS warning", []),
        ("A/C", []),
        ("Speed km/h", []),
        ("Door open", []),
        ("4WD", []),
        ("Warning light", ["vague"]),
        ("Icon 12", ["vague"]),
        ("High/low beam", ["several"]),
        ("Horn or siren", ["several"]),
        ("Left, right", ["several"]),
    ],
)
def test_unclear_names(name, issues):
    assert checks.find_issues(ProjectRequirement(name=name)) == issues


# ---- saving ----


def test_a_changed_preview_cannot_be_saved(client, upload, project):
    found = upload("a.csv", as_csv(SPEC_LIST))
    stale = found.revision
    imports.change_settings(found, heading_row=None, columns={"name": 2}, update_existing=False)
    url = reverse("requirements:import_save", args=[found.pk])
    for revision in (stale, "", "x", "²"):
        page = client.post(url, {"revision": revision}, follow=True)
        assert "Check it again" in page.text
    assert not project.requirements.exists()


def test_saving_twice_adds_once(client, upload, save, project):
    found = save(upload("a.csv", as_csv(SPEC_LIST)))
    client.post(reverse("requirements:import_save", args=[found.pk]), {"revision": found.revision})
    assert project.requirements.count() == 10


def test_the_original_list_is_kept(client, upload, save):
    found = save(upload("a.csv", as_csv(SPEC_LIST)))
    assert found.table[3] == [4, SPEC_LIST[3]]
    assert "Low oil pressure" in client.get(found.get_absolute_url()).text
    entry = AuditLog.objects.get(action="import")
    assert entry.changes["Requirements"][1] == "10 added, 0 updated, 0 left out"


def test_discard_only_works_before_saving(client, upload, save, project):
    found = upload("a.txt", b"ABS")
    client.post(reverse("requirements:import_discard", args=[found.pk]))
    assert not RequirementImport.objects.exists()
    saved = save(upload("a.txt", b"ABS"))
    client.post(reverse("requirements:import_discard", args=[saved.pk]))
    assert RequirementImport.objects.filter(pk=saved.pk).exists()


def test_viewers_cannot_change_anything(client_for, viewer, upload, project):
    found = upload("a.txt", b"ABS")
    client = client_for(viewer)
    for url in (
        found.get_absolute_url(),
        reverse("requirements:import_save", args=[found.pk]),
        reverse("requirements:import_discard", args=[found.pk]),
        reverse("requirements:upload", args=[project.pk]),
        reverse("requirements:requirement_bulk", args=[project.pk]),
    ):
        assert client.post(url, {"action": "edit", "revision": 1}).status_code == 403
    assert not project.requirements.exists()


def test_a_large_list_takes_few_queries(upload, editor, django_assert_max_num_queries):
    names = "\n".join(f"Icon number {n} lamp" for n in range(tables.MAX_ROWS))
    found = upload("a.txt", names.encode())
    with django_assert_max_num_queries(40):
        imports.save(found.pk, found.revision, editor)
    assert ProjectRequirement.objects.count() == tables.MAX_ROWS


# ---- by hand ----


def test_adding_by_hand(client, project):
    url = reverse("requirements:requirement_create", args=[project.pk])
    response = client.post(url, {"identifier": "A", "name": "ABS", "another": "1"})
    assert response["Location"] == url
    client.post(url, {"identifier": "B", "name": "Horn"})
    assert [(r.name, r.position) for r in project.requirements.all()] == [("ABS", 1), ("Horn", 2)]
    for identifier in ("a", "???"):
        assert client.post(url, {"identifier": identifier, "name": "X"}).status_code == 200
    assert project.requirements.count() == 2


def test_database_refuses_a_repeated_id(project):
    RequirementFactory(project=project, identifier="REQ-1")
    with pytest.raises(IntegrityError), transaction.atomic():
        RequirementFactory(project=project, identifier="req 1")


def test_accepting_an_issue_until_a_new_one_appears(client, project):
    requirement = RequirementFactory(project=project, name="Warning", issues=["vague"])
    url = reverse("requirements:requirement_update", args=[requirement.pk])
    assert "doesn't say what" in client.get(url).context["object"].issue_messages[0]

    def state():
        found = ProjectRequirement.objects.with_attention().get()
        return found.issues, found.needs_attention

    client.post(url, {"name": "Warning", "is_checked": "on"})
    assert state() == (["vague"], False)
    client.post(url, {"name": "Warning", "is_checked": "on", "notes": "Same issue"})
    assert state() == (["vague"], False)
    client.post(url, {"name": "High/low beam", "is_checked": "on"})
    assert state() == (["several"], True)
    client.post(url, {"name": "High beam"})
    assert state() == ([], False)


def test_choosing_a_category_settles_an_unknown_one(client, project):
    requirement = RequirementFactory(
        project=project, category_as_written="Bremsen", issues=["category"]
    )
    category = Category.objects.first()
    data = {"action": "edit", "confirm": "1", "ids": [requirement.pk], "category": category.pk}
    client.post(reverse("requirements:requirement_bulk", args=[project.pk]), data)
    requirement.refresh_from_db()
    assert (requirement.category, requirement.issues) == (category, [])
    assert requirement.category_as_written == "Bremsen"


def test_bulk_actions_stay_inside_the_project(client_for, admin, project):
    mine, other = RequirementFactory(project=project), RequirementFactory()
    url = reverse("requirements:requirement_bulk", args=[project.pk])
    client = client_for(admin)
    data = {"action": "delete", "confirm": "1"}
    client.post(url, {**data, "ids": [mine.pk, other.pk]})
    assert list(ProjectRequirement.objects.all()) == [other]
    client.post(url, {**data, "everything": "on", "query": ""})
    assert list(ProjectRequirement.objects.all()) == [other]


def test_editors_cannot_bulk_delete(client, project):
    requirement = RequirementFactory(project=project)
    url = reverse("requirements:requirement_bulk", args=[project.pk])
    data = {"action": "delete", "confirm": "1", "ids": [requirement.pk]}
    assert client.post(url, data).status_code == 403


def test_filters(client, project):
    category = Category.objects.first()
    vehicle = VehicleType.objects.first()
    full = RequirementFactory(
        project=project,
        name="ABS",
        identifier="A",
        category=category,
        vehicle_type=vehicle,
        description="x",
    )
    vague = RequirementFactory(project=project, name="Warning", issues=["vague"])
    twins = set(RequirementFactory.create_batch(2, project=project, name="Horn"))
    RequirementFactory(name="ABS")  # another project's twin doesn't count
    url = reverse("requirements:requirement_list", args=[project.pk])
    for query, expected in (
        ({"category": category.pk}, {full}),
        ({"vehicle_type": vehicle.pk}, {full}),
        ({"attention": "yes"}, {vague, *twins}),
        ({"attention": "no"}, {full}),
        ({"issue": "vague"}, {vague}),
        ({"issue": "same_name"}, twins),
        ({"missing": "identifier"}, {vague, *twins}),
        ({"missing": "category"}, {vague, *twins}),
        ({"q": "warn"}, {vague}),
    ):
        assert set(client.get(url, query).context["object_list"]) == expected, query


def test_export_can_be_uploaded_again(client, upload, save, project):
    save(upload("a.csv", as_csv([*SPEC_LIST, ["X", "Odd one", "Bremsen", "", "=1+1"]])))
    response = client.get(reverse("requirements:requirement_export", args=[project.pk]))
    found = upload("again.xlsx", response.content, update_existing=True)
    assert outcomes(found) == ["unchanged"] * 11


@pytest.mark.parametrize("kind", ["xlsx", "csv"])
def test_templates_map_themselves(client, upload, kind):
    content = client.get(reverse(f"requirements:template_{kind}")).content
    file_format, table = tables.read_file(f"t.{kind}", content)
    columns = tables.suggest_columns(table, tables.find_heading_row(table, file_format))
    assert columns == {field.name: i for i, field in enumerate(tables.FIELDS)}


def test_names_are_escaped(client, upload, project):
    found = upload("a.txt", b"<img src=x>\n")
    assert "<img src=x>" not in client.get(found.get_absolute_url()).text


def test_another_editor_can_finish_an_upload(client_for, upload, project):
    found = upload("a.txt", b"ABS")
    url = reverse("requirements:import_save", args=[found.pk])
    client_for(UserFactory(role="editor")).post(url, {"revision": found.revision})
    assert project.requirements.count() == 1


def test_read_errors_are_one_type():
    with pytest.raises(SpreadsheetError):
        tables.read_pasted("   \n")
