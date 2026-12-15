"""Describing, reviewing, clearing, filtering and removing icons, and the concepts they show."""

import io

import pytest
from django.core.files.storage import default_storage
from django.db import IntegrityError, transaction
from django.urls import reverse
from openpyxl import load_workbook

from apps.assets import imports
from apps.assets.models import ApprovalRecord, Asset, AssetVariant, IconConcept
from apps.core.models import AuditLog
from apps.licensing.models import AssetSource
from apps.references.models import OEMReference
from apps.taxonomy.models import Category, Tag, TermSynonym, VehicleType
from services import bulk_import, licensing
from services.licensing import Use
from services.suggestions import Suggester
from tests.factories import (
    AssetFactory,
    ConceptFactory,
    LicenceFactory,
    UserFactory,
    VariantFactory,
    license_asset,
)
from tests.test_bulk_import import excel
from tests.test_uploads import icon, send  # noqa: F401

pytestmark = pytest.mark.django_db
BULK = "/library/assets/bulk/"


def edit(client, asset, query="", **data):
    url = reverse("assets:asset_update", args=[asset.pk]) + query
    return client.post(url, {"name": asset.name, **data})


# ---- editing one icon ----


def test_describing_an_icon(client_for, editor):
    asset, concept, licence = AssetFactory(), ConceptFactory(), LicenceFactory()
    edit(
        client_for(editor),
        asset,
        name="ABS",
        concept=concept.pk,
        design="Outline",
        licence=licence.pk,
        evidence="Invoice 12",
    )
    asset = Asset.objects.get()
    assert (asset.name, asset.concept, asset.variant.name) == ("ABS", concept, "Outline")
    assert (asset.licence_link.licence, asset.licence_link.evidence) == (licence, "Invoice 12")
    assert asset.status == "pending"
    changes = AuditLog.objects.filter(object_repr="ABS", action="update").first().changes
    assert "Name" in changes


def test_design_names_are_reused_whatever_their_case(client_for, editor):
    variant = VariantFactory(name="Outline")
    for design in ("outline", " OUTLINE "):
        edit(client_for(editor), AssetFactory(), concept=variant.concept_id, design=design)
    assert AssetVariant.objects.get().assets.count() == 2


def test_save_and_approve(client_for, editor):
    asset, concept = AssetFactory(), ConceptFactory()
    client = client_for(editor)
    response = edit(client, asset, decision="approved")
    assert response.status_code == 200
    assert "Choose what the icon shows" in response.text
    assert Asset.objects.get().status == "pending"
    edit(client, asset, concept=concept.pk, decision="approved")
    assert Asset.objects.get().status == "approved"
    record = ApprovalRecord.objects.get()
    assert (record.status, record.decided_by_name) == ("approved", "eddie")


def test_changing_what_an_approved_icon_shows_reopens_its_review(client_for, editor):
    asset = AssetFactory(variant=VariantFactory(), status="approved")
    client = client_for(editor)
    same = {"concept": asset.variant.concept_id, "design": "Standard"}
    edit(client, asset, **same, notes="Only a note")
    assert Asset.objects.get().status == "approved"
    edit(client, asset, concept=ConceptFactory().pk)
    assert Asset.objects.get().status == "pending"
    assert "changed" in ApprovalRecord.objects.get().comment


def test_database_refuses_approval_without_a_concept():
    with pytest.raises(IntegrityError), transaction.atomic():
        AssetFactory(status="approved")


def test_approval_records_cannot_be_edited(client_for, editor):
    asset = AssetFactory(variant=VariantFactory())
    edit(client_for(editor), asset, concept=asset.variant.concept_id, decision="approved")
    with pytest.raises(Exception, match="(?i)append|edit|change"):
        ApprovalRecord.objects.update(comment="rewritten")


def test_review_queue_visits_each_icon_once_then_starts_again(client_for, editor):
    first, second = AssetFactory(), AssetFactory()
    client = client_for(editor)

    def page_for(asset):
        return reverse("assets:asset_update", args=[asset.pk]) + "?queue=1"

    assert client.get("/library/assets/review/")["Location"] == page_for(first)
    skipped = client.get(page_for(first)).context["skip_url"]
    assert client.get(skipped)["Location"] == page_for(second)
    done = edit(client, second, "?queue=1", concept=ConceptFactory().pk, decision="approved")
    assert client.get(done["Location"])["Location"] == page_for(first)
    done = edit(client, first, "?queue=1", decision="rejected")
    assert client.get(done["Location"])["Location"] == reverse("assets:asset_list")


@pytest.mark.parametrize("after", ["x", "-1", "9" * 40, "²"])
def test_review_queue_survives_odd_input(client_for, editor, after):
    AssetFactory()
    response = client_for(editor).get("/library/assets/review/", {"after": after})
    assert response.status_code == 302


# ---- suggestions ----


def test_suggestions_use_aliases_and_synonyms_but_stay_suggestions():
    abs_warning = ConceptFactory(name="ABS warning")
    engine = ConceptFactory(name="Check engine")
    engine.aliases.create(name="Malfunction indicator")
    TermSynonym.objects.get_or_create(term="Antilock", defaults={"canonical": "ABS"})
    suggester = Suggester()
    assert suggester.suggest("abs-warning")[0].concept == abs_warning
    assert suggester.suggest("abs-warning")[0].reason == "Same name"
    assert suggester.suggest("antilock warning")[0].concept == abs_warning
    assert suggester.suggest("malfunction indicator")[0].concept == engine
    assert suggester.suggest("Check engines")[0].concept == engine
    assert suggester.suggest("Horn") == []
    assert suggester.suggest("???") == []


def test_suggestions_work_with_an_empty_library():
    TermSynonym.objects.all().delete()
    assert Suggester().suggest("Horn") == []


# ---- what an icon may be used for ----


def test_clearance_filter_and_explanation_agree():
    """`cleared_for` and `blocked_because` state the same rules twice. This keeps them in step."""
    oem = AssetSource.objects.create(name="Manual", source_type="oem_reference")
    pack = AssetSource.objects.create(name="Pack", source_type="open_source")
    AssetFactory()
    for source in (None, oem, pack):
        for terms in (True, False):
            for link in (True, False):
                for allowed in ("yes", "no", "unknown"):
                    license_asset(
                        AssetFactory(source=source),
                        terms_verified=terms,
                        link_verified=link,
                        commercial_use=allowed,
                        redistribution="yes",
                    )
    for use in Use:
        cleared = set(Asset.objects.filter(licensing.cleared_for(use)))
        explained = {a for a in Asset.objects.all() if not licensing.blocked_because(a, use)}
        assert cleared == explained
        assert 0 < len(cleared) < Asset.objects.count()


def test_changing_a_licence_or_its_evidence_removes_verification(client_for, editor):
    asset = license_asset(AssetFactory())
    licence = asset.licence_link.licence
    client = client_for(editor)
    edit(client, asset, licence=licence.pk, notes="Unrelated")
    assert Asset.objects.get().licence_link.verification_status == "verified"
    edit(client, asset, licence=licence.pk, evidence="New")
    assert Asset.objects.get().licence_link.verification_status == "unverified"


def test_detail_page_explains_what_blocks_each_use(client_for, viewer):
    asset = license_asset(AssetFactory(), commercial_use="no")
    page = client_for(viewer).get(asset.get_absolute_url())
    reasons = dict(page.context["uses"])
    assert reasons["Internal use"] == ""
    assert "commercial use" in reasons["Production dashboards"].lower()


# ---- bulk actions ----


def test_bulk_approval_skips_icons_without_a_concept(client_for, editor):
    ready, unknown = AssetFactory(variant=VariantFactory()), AssetFactory()
    data = {
        "action": "approved",
        "ids": [ready.pk, unknown.pk, "x", "9" * 30],
        "query": "view=list",
    }
    response = client_for(editor).post(BULK, data, follow=True)
    assert response.redirect_chain[0][0].endswith("?view=list")
    assert "1 icon skipped" in response.text
    assert set(Asset.objects.filter(status="approved")) == {ready}
    assert ApprovalRecord.objects.count() == 1


def test_everything_means_everything_the_filters_match(client_for, editor):
    AssetFactory.create_batch(60, name="Lamp", variant=VariantFactory())
    other = AssetFactory(name="Horn", variant=VariantFactory())
    data = {"action": "approved", "everything": "on", "query": "q=lamp&page=2"}
    client = client_for(editor)
    assert "This affects <strong>60 icons</strong>" in client.post(BULK, data).text
    assert not Asset.objects.filter(status="approved").exists()
    client.post(BULK, {**data, "confirm": "1"})
    assert list(Asset.objects.filter(status="pending")) == [other]


def test_bulk_edit_changes_only_what_is_filled_in(client_for, editor):
    tag, other_tag = Tag.objects.create(name="Old"), Tag.objects.create(name="New")
    source = AssetSource.objects.create(name="Pack")
    asset = license_asset(AssetFactory(variant=VariantFactory(), status="approved"))
    asset.tags.add(tag)
    client = client_for(editor)
    data = {"action": "edit", "ids": [asset.pk], "query": ""}
    assert "Empty fields leave them" in client.post(BULK, data).text
    client.post(BULK, {**data, "confirm": "1", "source": source.pk, "tags": [tag.pk, other_tag.pk]})
    asset = Asset.objects.get()
    assert asset.source == source
    assert set(asset.tags.all()) == {tag, other_tag}
    assert asset.status == "approved"
    assert asset.licence_link.verification_status == "verified"
    licence = LicenceFactory()
    concept = ConceptFactory()
    client.post(BULK, {**data, "confirm": "1", "licence": licence.pk, "concept": concept.pk})
    asset = Asset.objects.get()
    assert (asset.concept, asset.status) == (concept, "pending")
    assert asset.licence_link.licence == licence
    assert asset.licence_link.verification_status == "unverified"


def test_bulk_concepts_from_names(client_for, editor):
    known = ConceptFactory(name="Horn")
    known.aliases.create(name="Klaxon")
    taken = VariantFactory()
    for name in ("Horn", "Klaxon", "Side stand", "side-stand"):
        AssetFactory(name=name)
    kept = AssetFactory(name="Anything", variant=taken)
    ids = list(Asset.objects.values_list("pk", flat=True))
    data = {
        "action": "concepts",
        "ids": ids,
        "confirm": "1",
        "category": Category.objects.first().pk,
    }
    client_for(editor).post(BULK, data)
    assert known.variants.get().assets.count() == 2
    assert IconConcept.objects.get(name="Side stand").variants.get().assets.count() == 2
    assert Asset.objects.get(pk=kept.pk).variant == taken
    assert not Asset.objects.exclude(status="pending").exists()


def test_bulk_verification_needs_verified_terms(client_for, admin, editor):
    good = license_asset(AssetFactory(), link_verified=False)
    bad = license_asset(AssetFactory(), terms_verified=False, link_verified=False)
    none = AssetFactory()
    data = {"action": "verify", "ids": [good.pk, bad.pk, none.pk]}
    assert client_for(editor).post(BULK, data).status_code == 403
    page = client_for(admin).post(BULK, data, follow=True)
    assert "2 icons skipped" in page.text
    verified = Asset.objects.filter(licensing.cleared_for(Use.INTERNAL))
    assert list(verified) == [good]
    assert verified.get().licence_link.verified_by == admin


def test_bulk_reject_records_the_reason(client_for, editor):
    asset = AssetFactory()
    data = {"action": "rejected", "ids": [asset.pk]}
    client = client_for(editor)
    assert "Reason" in client.post(BULK, data).text
    assert Asset.objects.get().status == "pending"
    client.post(BULK, {**data, "confirm": "1", "comment": "Too detailed"})
    assert Asset.objects.get().status == "rejected"
    assert ApprovalRecord.objects.get().comment == "Too detailed"


@pytest.mark.parametrize("action", ["", "nonsense", "delete", "verify"])
def test_bulk_actions_need_their_own_permission(client_for, editor, action):
    asset = AssetFactory()
    data = {"action": action, "ids": [asset.pk], "confirm": "1"}
    assert client_for(editor).post(BULK, data).status_code == 403
    assert Asset.objects.exists()


def test_delete_removes_the_files_too(send, client_for, admin, django_capture_on_commit_callbacks):  # noqa: F811
    send({"a.svg": icon()})
    asset = Asset.objects.get()
    files = [asset.original.name, asset.cleaned.name, asset.thumbnail.name]
    assert all(default_storage.exists(name) for name in files)
    data = {"action": "delete", "ids": [asset.pk]}
    client = client_for(admin)
    assert "undone" in client.post(BULK, data).text
    with django_capture_on_commit_callbacks(execute=True):
        client.post(BULK, {**data, "confirm": "1"})
    assert not Asset.objects.exists()
    assert not any(default_storage.exists(name) for name in files)
    assert AuditLog.objects.filter(action="delete", object_repr="A").exists()


# ---- finding icons ----


def found(client, **query):
    response = client.get(reverse("assets:asset_list"), query)
    assert response.status_code == 200
    return {asset.name for asset in response.context["object_list"]}


def test_search_reaches_names_concepts_and_aliases(client_for, viewer):
    concept = ConceptFactory(name="Check engine", function="Reports an emissions fault")
    concept.aliases.create(name="MIL")
    AssetFactory(name="Lamp", variant=VariantFactory(concept=concept, name="Outline"))
    AssetFactory(name="Horn")
    client = client_for(viewer)
    for query in ("lamp", "engine", "mil", "emissions", "outline engine"):
        assert found(client, q=query) == {"Lamp"}, query
    assert found(client, q="lamp horn") == set()


def test_every_filter(client_for, viewer):
    motorcycle = VehicleType.objects.get(name="Motorcycle")
    tag = Tag.objects.create(name="Night")
    source = AssetSource.objects.create(name="Pack")
    concept = ConceptFactory()
    concept.vehicle_types.add(motorcycle)
    concept.tags.add(tag)
    full = license_asset(
        AssetFactory(
            name="Full",
            variant=VariantFactory(concept=concept),
            status="approved",
            source=source,
            warnings=["Odd"],
        ),
        redistribution="yes",
    )
    license_asset(AssetFactory(name="Partial", format="png"), link_verified=False)
    AssetFactory(name="Bare", format="png")
    client = client_for(viewer)
    expected = {
        ("status", "approved"): {"Full"},
        ("status", "pending"): {"Partial", "Bare"},
        ("concept", "yes"): {"Full"},
        ("concept", "no"): {"Partial", "Bare"},
        ("category", concept.category_id): {"Full"},
        ("vehicle_type", motorcycle.pk): {"Full"},
        ("tag", tag.pk): {"Full"},
        ("format", "png"): {"Partial", "Bare"},
        ("source", source.pk): {"Full"},
        ("licence", full.licence_link.licence_id): {"Full"},
        ("licence_status", "none"): {"Bare"},
        ("licence_status", "not_verified"): {"Partial", "Bare"},
        ("licence_status", "verified"): {"Full"},
        ("cleared", "internal"): {"Full"},
        ("cleared", "production"): {"Full"},
        ("cleared", "redistribution"): {"Full"},
        ("flagged", "yes"): {"Full"},
        ("flagged", "no"): {"Partial", "Bare"},
        ("format", "nonsense"): {"Full", "Partial", "Bare"},
    }
    assert {key: found(client, **{key[0]: key[1]}) for key in expected} == expected


def test_import_filter(send, client_for, viewer):  # noqa: F811
    send({"a.svg": icon(1)})
    job = send({"b.svg": icon(2)})
    assert found(client_for(viewer), job=job.pk) == {"B"}


def test_sorting_and_both_layouts(client_for, viewer):
    AssetFactory(name="B", size=1)
    AssetFactory(name="A", size=9)
    client = client_for(viewer)
    for sort, order in {"name": "AB", "oldest": "BA", "newest": "AB", "size": "AB"}.items():
        for view in ("grid", "list"):
            page = client.get(reverse("assets:asset_list"), {"sort": sort, "view": view})
            assert "".join(a.name for a in page.context["object_list"]) == order
            assert page.context["view_mode"] == view


def test_list_page_query_count_does_not_grow(client_for, viewer, django_assert_max_num_queries):
    client = client_for(viewer)
    for _ in range(40):
        license_asset(AssetFactory(variant=VariantFactory()))
    with django_assert_max_num_queries(30):
        client.get(reverse("assets:asset_list"), {"view": "list"})


def test_viewers_get_no_selection_controls(client_for, viewer, editor):
    AssetFactory()
    url = reverse("assets:asset_list")
    assert 'name="ids"' not in client_for(viewer).get(url).text
    assert 'name="ids"' in client_for(editor).get(url).text


def test_names_are_escaped(client_for, admin):
    asset = AssetFactory(name="<img src=x>", original_name="<b>.svg", warnings=["<i>"])
    client = client_for(admin)
    for url in (
        reverse("assets:asset_list"),
        asset.get_absolute_url(),
        reverse("assets:asset_update", args=[asset.pk]),
    ):
        assert "<img src=x>" not in client.get(url).text


# ---- concepts and designs ----


def test_concept_aliases_belong_to_one_concept(client_for, editor):
    ConceptFactory(name="Check engine").aliases.create(name="MIL")
    data = {"name": "Other", "category": Category.objects.first().pk, "aliases": "mil"}
    response = client_for(editor).post(reverse("assets:concept_create"), data)
    assert response.status_code == 200
    assert not IconConcept.objects.filter(name="Other").exists()


def test_concept_in_use_cannot_be_deleted(client_for, admin):
    variant = AssetFactory(variant=VariantFactory()).variant
    client = client_for(admin)
    for stem, record in (("concept", variant.concept), ("variant", variant)):
        page = client.post(reverse(f"assets:{stem}_delete", args=[record.pk]), follow=True)
        assert "in use" in page.text
    assert AssetVariant.objects.get() == variant


def test_duplicate_designs_are_refused(client_for, editor):
    variant = VariantFactory(name="Outline")
    data = {"concept": variant.concept_id, "name": "OUTLINE"}
    response = client_for(editor).post(reverse("assets:variant_create"), data)
    assert "already has a design" in response.text


def test_concept_filters(client_for, viewer):
    approved = AssetFactory(variant=VariantFactory(), status="approved").concept
    pending = AssetFactory(variant=VariantFactory()).concept
    empty = ConceptFactory()
    client = client_for(viewer)
    for value, expected in {
        "approved": {approved},
        "some": {approved, pending},
        "none": {empty},
    }.items():
        page = client.get(reverse("assets:concept_list"), {"icons": value})
        assert set(page.context["object_list"]) == expected
    counts = {
        c: c.asset_count for c in client.get(reverse("assets:concept_list")).context["object_list"]
    }
    assert counts == {approved: 1, pending: 1, empty: 0}


def test_design_filters(client_for, viewer):
    used, unused = AssetFactory(variant=VariantFactory()).variant, VariantFactory()
    AssetFactory.create_batch(2, variant=used)
    client = client_for(viewer)
    for value, expected in {"some": [(used, 3)], "none": [(unused, 0)]}.items():
        page = client.get(reverse("assets:variant_list"), {"icons": value})
        assert [(v, v.asset_count) for v in page.context["object_list"]] == expected


# ---- Excel ----


def load(spec, file, actor, **options):
    rows, _ = bulk_import.read_file(spec, file)
    options = {"update_existing": True, "source": "x.xlsx", **options}
    return [(row.outcome, row.errors) for row in bulk_import.run(spec, rows, actor, **options).rows]


def test_concepts_from_excel(admin):
    category = Category.objects.first()
    result = load(
        imports.CONCEPTS,
        excel(
            ["Name", "Category", "Other names", "Vehicle types"],
            ["ABS warning", category.name, "ABS light; ABS fault", "Motorcycle"],
            ["Horn", "No such category", None, None],
        ),
        admin,
    )
    assert [str(outcome) for outcome, _ in result] == ["created", "error"]
    concept = IconConcept.objects.get()
    assert {a.name for a in concept.aliases.all()} == {"ABS light", "ABS fault"}
    assert [v.name for v in concept.vehicle_types.all()] == ["Motorcycle"]


def test_asset_export_can_be_edited_and_uploaded_again(client_for, admin):
    concept = ConceptFactory(name="Horn")
    asset = AssetFactory(name="Before")
    AssetFactory(name="Untouched")
    response = client_for(admin).get(reverse("assets:asset_export"))
    content = b"".join(response) if response.streaming else response.content
    rows = [
        list(row) for row in load_workbook(io.BytesIO(content)).active.iter_rows(values_only=True)
    ]
    headings = rows[0]
    row = next(r for r in rows[1:] if r[headings.index("Name")] == "Before")
    row[headings.index("Name")] = "After"
    row[headings.index("Concept")] = "horn"
    missing = [None] * len(headings)
    missing[headings.index("Asset ID")] = 999999
    missing[headings.index("Name")] = "Ghost"
    result = load(imports.ASSETS, excel(*rows, missing), admin)
    asset.refresh_from_db()
    assert (asset.name, asset.concept) == ("After", concept)
    assert sorted(str(outcome) for outcome, _ in result) == ["error", "unchanged", "updated"]
    assert Asset.objects.count() == 2


# ---- references and dashboard ----


def test_reference_links_to_concepts(client_for, editor):
    concept = ConceptFactory()
    client = client_for(editor)
    data = {"title": "Rider manual", "kind": "manual", "section": "p. 12", "concepts": [concept.pk]}
    client.post(reverse("references:reference_create"), data)
    reference = OEMReference.objects.get(title="Rider manual")
    assert reference.concepts.get() == concept
    assert "Rider manual, p. 12" in client.get(concept.get_absolute_url()).text
    page = client.get(reverse("references:reference_list"), {"concept": concept.pk})
    assert list(page.context["object_list"]) == [reference]


def test_references_reject_unsafe_links(client_for, editor):
    data = {"title": "Bad", "kind": "other", "url": "javascript:alert(1)"}
    client_for(editor).post(reverse("references:reference_create"), data)
    assert not OEMReference.objects.filter(title="Bad").exists()


def test_dashboard_counts_come_from_the_library(client_for, viewer):
    AssetFactory(variant=VariantFactory(), status="approved", name="Approved one")
    AssetFactory.create_batch(2)
    page = client_for(viewer).get("/")
    counts = {str(label): total for label, total, _ in page.context["asset_stats"]}
    assert 1 in counts.values() and 2 in counts.values()
    assert "Approved one" in page.text
    client = client_for(viewer)
    for _, total, query in page.context["asset_stats"]:
        listing = client.get(f"{reverse('assets:asset_list')}?{query}")
        assert listing.context["paginator"].count == total
    assert client_for(UserFactory()).get("/").context.get("recent_assets") in (None, [])
