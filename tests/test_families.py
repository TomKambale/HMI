"""Choosing a concept and deciding once for every design of an icon."""

import importlib

import pytest
from django.apps import apps
from django.contrib.auth.models import Permission
from django.urls import reverse

from apps.assets.models import ApprovalRecord, Asset, AssetVariant, IconConcept, ImportItem
from apps.core.models import AuditLog
from apps.taxonomy.models import Category
from services import assets, families
from services.asset_import.names import family_key, read_name
from services.roles import set_role
from tests.factories import AssetFactory, ConceptFactory, UserFactory, VariantFactory
from tests.test_assets import BULK, edit
from tests.test_uploads import icon, make_zip, send  # noqa: F401

pytestmark = pytest.mark.django_db
DESIGNS = {"line": "Line", "solid": "Solid", "color": "Colour"}


def make_icon(name="fuel", pack="pack", **fields):
    """One icon with three designs. Returns [line, solid, colour]."""
    paths = [f"{pack}-all-svg/{pack}/{folder}/{name}.svg" for folder in DESIGNS]
    return [
        AssetFactory(
            name=name.capitalize(), original_name=path, family=family_key(path, 1), **fields
        )
        for path in paths
    ]


def state(*files):
    """(concept name, design, status) of each file, as stored now."""
    found = Asset.objects.select_related("variant__concept").in_bulk([f.pk for f in files])
    return [
        (a.concept and a.concept.name, a.variant and a.variant.name, a.status)
        for a in (found[f.pk] for f in files)
    ]


def give(asset, concept, status="pending"):
    asset.variant = assets.get_variant(concept, read_name(asset.original_name).design)
    asset.status = status
    asset.save()


def bulk(client, action, files, **data):
    ids = [file.pk for file in files]
    return client.post(BULK, {"action": action, "ids": ids, "query": "", **data}, follow=True)


# ---- reading paths ----


@pytest.mark.parametrize(
    ("path", "name", "design"),
    [
        ("pack-all-svg/pack/line/car-off.svg", "Car off", "Line"),
        ("pack-all-svg/pack/color/car-off.svg", "Car off", "Colour"),
        ("pack-color-svg/pack/ticket.svg", "Ticket", "Colour"),
        ("pack/line/queue-line.svg", "Queue line", "Line"),
        ("fuel-line.svg", "Fuel line", "Standard"),
        ("body-color.svg", "Body color", "Standard"),
        ("pack/solid/paint-fill.svg", "Paint fill", "Solid"),
        ("pack/solid/horn-solid.svg", "Horn", "Solid"),
        ("pack/line/grid-2x2.svg", "Grid 2x2", "Line"),
        ("48x48/fuel.png", "Fuel", "Standard"),
    ],
)
def test_designs_come_from_folders(path, name, design):
    hint = read_name(path)
    assert (hint.name, hint.design) == (name, design)


def test_designs_of_one_icon_share_a_key():
    same = [
        "travel-all-svg/travel/line/ticket.svg",
        "travel-all-svg/travel/solid/ticket.svg",
        "travel-color-svg/travel/ticket.svg",
        "travel-all-png/travel/48x48/ticket@2x.png",
    ]
    assert {family_key(path, number) for number, path in enumerate(same)} == {
        "travel/travel/ticket"
    }


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("pack/line/grid.svg", "pack/solid/grid-2x2.svg"),
        ("pack/line/queue.svg", "pack/solid/queue-line.svg"),
        ("travel/line/ticket.svg", "cinema/solid/ticket.svg"),
    ],
)
def test_different_icons_have_different_keys(first, second):
    assert family_key(first, 1) != family_key(second, 1)


@pytest.mark.parametrize("path", ["search.svg", "icons/line/search.svg", "line/search.svg"])
def test_files_without_a_named_pack_only_match_within_an_upload(path):
    assert family_key(path, 1) == family_key("solid/search.svg", 1)
    assert family_key(path, 1) != family_key(path, 2)


def test_long_paths_still_fit():
    assert len(family_key("ß" * 300 + "/" + "İ" * 190 + ".svg", 1)) <= 500


# ---- one icon at a time ----


def test_concept_and_approval_reach_every_design(client_for, editor):
    files, concept = make_icon(), ConceptFactory(name="Low fuel")
    line = files[0]
    page = edit(client_for(editor), line, concept=concept.pk, design="Line", follow="1")
    assert page.status_code == 302
    assert state(*files) == [("Low fuel", design, "pending") for design in DESIGNS.values()]
    data = {"concept": concept.pk, "design": "Line", "follow": "1", "decision": "approved"}
    edit(client_for(editor), line, **data)
    assert state(*files) == [("Low fuel", design, "approved") for design in DESIGNS.values()]
    comments = set(ApprovalRecord.objects.values_list("comment", flat=True))
    assert comments == {"", "Approved with its Line design."}
    assert AuditLog.objects.filter(action="approve").count() == 3


def test_unticking_the_box_changes_one_file(client_for, editor):
    files, concept = make_icon(), ConceptFactory(name="Low fuel")
    edit(client_for(editor), files[1], concept=concept.pk, design="Solid", decision="approved")
    assert state(*files) == [
        (None, None, "pending"),
        ("Low fuel", "Solid", "approved"),
        (None, None, "pending"),
    ]


def test_a_concept_chosen_on_purpose_is_left_alone(client_for, editor):
    files, other = make_icon(), ConceptFactory(name="Petrol station")
    give(files[2], other)
    data = {"design": "Line", "follow": "1", "decision": "approved"}
    response = client_for(editor).post(
        reverse("assets:asset_update", args=[files[0].pk]),
        {"name": "Fuel", "concept": ConceptFactory(name="Low fuel").pk, **data},
        follow=True,
    )
    assert "Its Colour design was left alone" in response.text
    assert state(*files) == [
        ("Low fuel", "Line", "approved"),
        ("Low fuel", "Solid", "approved"),
        ("Petrol station", "Colour", "pending"),
    ]


def test_changing_the_concept_moves_and_reopens_the_others(client_for, editor):
    files, old = make_icon(), ConceptFactory()
    for file in files:
        give(file, old, "approved")
    edit(client_for(editor), files[0], concept=ConceptFactory(name="New").pk, follow="1")
    assert [(name, status) for name, _, status in state(*files)] == [("New", "pending")] * 3


def test_only_the_decision_and_concept_spread(client_for, editor):
    files = make_icon()
    edit(client_for(editor), files[0], concept=ConceptFactory().pk, notes="Mine", follow="1")
    assert list(Asset.objects.order_by("pk").values_list("notes", flat=True)) == ["Mine", "", ""]
    assert not Asset.objects.filter(assetlicence__isnull=False).exists()


def test_approving_never_revives_a_rejected_design():
    files, concept = make_icon(), ConceptFactory()
    for file in files:
        give(file, concept)
    give(files[2], concept, "rejected")
    result = assets.set_status([files[0].pk], "approved", UserFactory(), follow=True)
    assert (result.changed, result.others) == (1, 1)
    assert [status for *_, status in state(*files)] == ["approved", "approved", "rejected"]


def test_rejecting():
    files, concept, actor = make_icon(), ConceptFactory(), UserFactory()
    assets.set_status([files[0].pk], "rejected", actor, "Not needed", follow=True)
    assert [status for *_, status in state(*files)] == ["rejected"] * 3
    assert ApprovalRecord.objects.filter(
        comment="Rejected with its Line design. Not needed"
    ).exists()
    # Rejecting an approved drawing is about that drawing.
    for file in files:
        give(file, concept, "approved")
    assets.set_status([files[0].pk], "rejected", actor, follow=True)
    assert [status for *_, status in state(*files)] == ["rejected", "approved", "approved"]


def test_returning_to_review_undoes_a_shared_approval():
    files, concept = make_icon(), ConceptFactory()
    for file in files:
        give(file, concept, "approved")
    assets.set_status([files[1].pk], "pending", UserFactory(), follow=True)
    assert [status for *_, status in state(*files)] == ["pending"] * 3


# ---- many icons at a time ----


def test_bulk_approval_fills_in_missing_concepts(client_for, editor):
    files, untouched = make_icon(), make_icon("horn")
    give(files[0], ConceptFactory(name="Low fuel"))
    page = bulk(client_for(editor), "approved", [*files, untouched[0]], follow="1")
    assert "3 icons approved" in page.text and "1 icon skipped" in page.text
    assert state(*files) == [("Low fuel", design, "approved") for design in DESIGNS.values()]
    assert state(*untouched) == [(None, None, "pending")] * 3


def test_bulk_edit_keeps_each_design(client_for, editor):
    files = make_icon()
    data = {"confirm": "1", "concept": ConceptFactory(name="Low fuel").pk, "design": ""}
    bulk(client_for(editor), "edit", files[:2], follow="1", **data)
    assert state(*files) == [("Low fuel", design, "pending") for design in DESIGNS.values()]


def test_naming_and_approving_a_pack(client_for, editor):
    fuel, horn, chosen = make_icon(), make_icon("horn"), make_icon("lamp")
    give(chosen[0], ConceptFactory(name="Low beam"))
    rejected = AssetFactory(status="rejected")
    picked = [fuel[0], horn[0], chosen[1], rejected]
    client = client_for(editor)
    page = bulk(client, "concepts", picked, follow="1")
    assert "also goes to their other designs (6)" in page.text
    assert 'name="follow" value="1"' in page.text
    category = Category.objects.first().pk
    bulk(client, "concepts", picked, follow="1", confirm="1", category=category, approve="on")
    assert state(*fuel) == [("Fuel", design, "approved") for design in DESIGNS.values()]
    assert state(*horn) == [("Horn", design, "approved") for design in DESIGNS.values()]
    # Its Line design already had a concept, so no "Lamp" was created.
    assert [name for name, *_ in state(*chosen)] == ["Low beam"] * 3
    assert not IconConcept.objects.filter(name="Lamp").exists()
    assert Asset.objects.get(pk=rejected.pk).status == "rejected"


def test_naming_without_approving_still_waits():
    files = make_icon()
    assigned, created, decision = assets.name_concepts(
        [files[0].pk], Category.objects.first(), UserFactory(), others=assets.Others.FOLLOW
    )
    assert (assigned, created, decision.changed) == (3, 1, 0)
    assert [status for *_, status in state(*files)] == ["pending"] * 3


def test_naming_and_approving_needs_the_right_to_approve(client_for, editor):
    set_role(editor, "viewer")
    for name in ("add_iconconcept", "view_asset"):
        editor.user_permissions.add(_permission(name))
    files = make_icon()
    category = Category.objects.first().pk
    data = {"action": "concepts", "ids": [files[0].pk], "confirm": "1", "category": category}
    assert client_for(editor).post(BULK, {**data, "approve": "on"}).status_code == 403
    assert not Asset.objects.exclude(variant=None).exists()


def _permission(codename):
    return Permission.objects.get(codename=codename)


def test_large_packs_take_few_queries(django_assert_max_num_queries):
    actor, category = UserFactory(), Category.objects.first()
    files = [make_icon(f"icon {n}") for n in range(60)]
    concepts = [ConceptFactory(name=f"Icon {n}") for n in range(60)]
    first = [line.pk for line, *_ in files]
    with django_assert_max_num_queries(45):
        assets.name_concepts(first, category, actor, others=assets.Others.FOLLOW, approve=True)
    assert Asset.objects.filter(status="approved").count() == 180
    assert IconConcept.objects.count() == len(concepts)


# ---- uploads ----


@pytest.fixture
def approved_line(send):  # noqa: F811
    send({"pack.zip": make_zip({"pack/line/fuel.svg": icon(1)})})
    line = Asset.objects.get()
    give(line, ConceptFactory(name="Low fuel"), "approved")
    return line


def test_late_designs_are_approved_with_a_reason(send, approved_line):  # noqa: F811
    job = send({"pack-color-svg.zip": make_zip({"pack/fuel.svg": icon(2)})})
    colour = Asset.objects.exclude(pk=approved_line.pk).get()
    assert state(colour) == [("Low fuel", "Colour", "approved")]
    record = ApprovalRecord.objects.get(asset=colour)
    assert record.comment.startswith("Approved automatically, because its Line design")
    assert "Approved automatically" in job.items.get().message


def test_late_designs_wait_if_only_the_concept_is_known(send, approved_line):  # noqa: F811
    give(approved_line, approved_line.concept, "pending")
    send({"pack.zip": make_zip({"pack/solid/fuel.svg": icon(2)})})
    assert state(Asset.objects.latest("pk")) == [("Low fuel", "Solid", "pending")]


def test_another_drawing_of_the_same_design_waits(send, approved_line):  # noqa: F811
    job = send({"pack.zip": make_zip({"pack/line/fuel.svg": icon(9)})})
    assert state(Asset.objects.latest("pk")) == [("Low fuel", "Line", "pending")]
    assert "already a Line design" in job.items.get().message


def test_a_rejected_design_or_a_warning_makes_late_ones_wait(send, approved_line):  # noqa: F811
    send(
        {
            "pack.zip": make_zip(
                {
                    "pack/solid/fuel.svg": b"<svg viewBox='0 0 48 48'"
                    b" xmlns='http://www.w3.org/2000/svg'><g/></svg>"
                }
            )
        }
    )
    blank = Asset.objects.latest("pk")
    assert blank.warnings and blank.status == "pending"
    give(blank, approved_line.concept, "rejected")
    job = send({"pack.zip": make_zip({"pack/color/fuel.svg": icon(3)})})
    assert state(Asset.objects.latest("pk")) == [("Low fuel", "Colour", "pending")]
    assert "another design was rejected" in job.items.get().message


def test_disagreeing_designs_give_nothing(send, approved_line):  # noqa: F811
    other = AssetFactory(family=approved_line.family, original_name="pack/solid/fuel.svg")
    give(other, ConceptFactory(), "approved")
    send({"pack.zip": make_zip({"pack/color/fuel.svg": icon(3)})})
    assert state(Asset.objects.latest("pk")) == [(None, None, "pending")]


def test_unrelated_loose_files_share_nothing(send):  # noqa: F811
    send({"search.svg": icon(1)})
    give(Asset.objects.get(), ConceptFactory(), "approved")
    send({"search.svg": icon(2)})
    assert state(Asset.objects.latest("pk")) == [(None, None, "pending")]


def test_uploaders_who_cannot_approve_do_not(send, approved_line, editor):  # noqa: F811
    set_role(editor, "viewer")
    editor.user_permissions.add(_permission("add_asset"))
    job = send({"pack.zip": make_zip({"pack/solid/fuel.svg": icon(2)})})
    assert state(Asset.objects.latest("pk")) == [("Low fuel", "Solid", "pending")]
    assert "you can't approve" in job.items.get().message


def test_details_files_give_the_concept_to_designs_without_one(send):  # noqa: F811
    ConceptFactory(name="Low fuel")
    files = {f"pack/{folder}/fuel.svg": icon(n) for n, folder in enumerate(DESIGNS)}
    details = b"File,Concept\npack/line/fuel.svg,Low fuel\n"
    send({"pack.zip": make_zip({**files, "details.csv": details})})
    assert sorted(state(*Asset.objects.all())) == [
        ("Low fuel", "Colour", "pending"),
        ("Low fuel", "Line", "pending"),
        ("Low fuel", "Solid", "pending"),
    ]


# ---- finding and correcting ----


def test_the_queue_stops_once_per_icon(client_for, editor):
    fuel, horn = make_icon(), make_icon("horn")
    client = client_for(editor)

    def page_for(asset):
        return reverse("assets:asset_update", args=[asset.pk]) + "?queue=1"

    assert client.get("/library/assets/review/")["Location"] == page_for(fuel[0])
    # Looking at another design first doesn't change where Skip goes.
    response = client.get(page_for(fuel[2]))
    assert "2 icons awaiting review (6 files)" in response.text
    assert client.get(response.context["skip_url"])["Location"] == page_for(horn[0])
    done = edit(client, horn[0], "?queue=1", follow="1", decision="rejected")
    assert client.get(done["Location"])["Location"] == page_for(fuel[0])
    # Decided alone, so its other designs still need someone.
    done = edit(client, fuel[0], "?queue=1", decision="rejected")
    assert client.get(done["Location"])["Location"] == page_for(fuel[1])


def test_one_file_per_icon_works_with_search_and_filters(client_for, viewer):
    fuel, horn = make_icon(), make_icon("horn")
    give(fuel[0], ConceptFactory(), "approved")
    client = client_for(viewer)

    def shown(**query):
        page = client.get(reverse("assets:asset_list"), {"show": "icons", **query})
        return set(page.context["object_list"])

    assert shown() == {fuel[0], horn[0]}
    assert shown(status="pending") == {fuel[1], horn[0]}
    assert shown(q="color fuel") == {fuel[2]}
    page = client.get(reverse("assets:asset_list"), {"show": "icons"})
    assert "Colour, Line, Solid" in page.text and "2 icons" in page.text


def test_selecting_everything_shown_once_decides_all_designs(client_for, editor):
    files = [*make_icon(), *make_icon("horn")]
    data = {"action": "rejected", "everything": "1", "query": "show=icons"}
    client_for(editor).post(BULK, {**data, "follow": "1", "confirm": "1"})
    assert [status for *_, status in state(*files)] == ["rejected"] * 6


def test_separating_and_grouping(client_for, editor):
    line, solid, colour = make_icon()
    loose = AssetFactory(name="Refuel")
    client = client_for(editor)
    bulk(client, "separate", [colour], confirm="1")
    assert families.others(Asset.objects.get(pk=line.pk)) == [solid]
    assert families.others(Asset.objects.get(pk=colour.pk)) == []
    page = bulk(client, "group", [solid, loose], confirm="1")
    assert "3 files are now designs of one icon" in page.text
    assert families.others(Asset.objects.get(pk=loose.pk)) == [line, solid]
    assert "at least two" in bulk(client, "group", [line], confirm="1").text
    assert AuditLog.objects.filter(changes__has_key="Designs of one icon").exists()
    assert not ApprovalRecord.objects.exists()


def test_viewers_cannot_regroup(client_for, viewer):
    files = make_icon()
    for action in ("group", "separate"):
        data = {"action": action, "ids": [f.pk for f in files], "confirm": "1"}
        assert client_for(viewer).post(BULK, data).status_code == 403


def test_icon_page_shows_the_other_designs(client_for, viewer):
    line, solid, colour = make_icon()
    page = client_for(viewer).get(line.get_absolute_url()).text
    assert solid.get_absolute_url() in page and colour.get_absolute_url() in page
    assert "Separate" not in page


# ---- existing libraries ----


def test_migration_sorts_out_existing_files():
    migration = importlib.import_module("apps.assets.migrations.0002_asset_family")
    concept, mixed_concept = ConceptFactory(), ConceptFactory()
    standard = VariantFactory(concept=concept)
    solid = VariantFactory(concept=concept, name="Solid")
    files = make_icon(status="approved", variant=standard)
    Asset.objects.filter(pk=files[1].pk).update(variant=solid)
    mixed = VariantFactory(concept=mixed_concept)
    lamps = make_icon("lamp", status="approved", variant=mixed)
    loose = AssetFactory(original_name="lamp.svg", variant=mixed)
    grid = AssetFactory(name="Grid", original_name="pack/line/grid-2x2.svg")
    renamed = AssetFactory(name="My grid", original_name="pack/solid/grid-2x2.svg")
    Asset.objects.update(family="")
    migration.group_files(apps, None)

    names = [design for _, design, _ in state(*files)]
    assert names == ["Line", "Solid", "Colour"]
    assert {status for *_, status in state(*files, *lamps)} == {"approved"}
    assert not AssetVariant.objects.filter(concept=concept, name="Standard").exists()
    # "lamp.svg" really is Standard, and "Solid" wasn't misread, so neither moves.
    assert [design for _, design, _ in state(*lamps, loose)] == [
        "Line",
        "Standard",
        "Colour",
        "Standard",
    ]
    assert Asset.objects.get(pk=grid.pk).name == "Grid 2x2"
    assert Asset.objects.get(pk=renamed.pk).name == "My grid"
    for asset in Asset.objects.exclude(pk=loose.pk):
        assert asset.family == family_key(asset.original_name, 1)
    assert Asset.objects.get(pk=loose.pk).family == loose.own_family
    entry = AuditLog.objects.get(object_id=files[0].pk, changes__has_key="Design")
    assert (entry.actor_name, entry.changes["Design"]) == ("system", ["Standard", "Line"])


def test_migration_uses_the_upload_for_loose_files(send):  # noqa: F811
    job = send({"line/search.svg": icon(1)})
    Asset.objects.update(family="")
    importlib.import_module("apps.assets.migrations.0002_asset_family").group_files(apps, None)
    assert ImportItem.objects.get().job == job
    asset = Asset.objects.get()
    assert asset.family == family_key(asset.original_name, job.pk)
