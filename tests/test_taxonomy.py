import pytest
from django.db import IntegrityError
from django.urls import reverse

from apps.core.models import AuditLog
from apps.core.text import normalise
from apps.taxonomy.forms import CategoryForm, TagForm, TermSynonymForm, VehicleTypeForm
from apps.taxonomy.models import Category, CategoryAlias, Tag, TermSynonym, VehicleType

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  Low-Beam_HEADLAMP ", "low beam headlamp"),
        ("Battery & Charging", "battery and charging"),
        ("ABS", "abs"),
        ("ＡＢＳ", "abs"),
        ("Öldruck", "öldruck"),
        ("!!!", ""),
    ],
)
def test_normalise(raw, expected):
    assert normalise(raw) == expected


def category_data(**extra):
    return {"name": "Cooling", "sort_order": 5, "is_active": "on", **extra}


def test_starting_taxonomy_is_loaded():
    assert Category.objects.count() == 20
    assert CategoryAlias.objects.get(normalised_name="brakes").category.name == "Braking system"
    assert VehicleType.objects.get(name="ATV").parent.name == "Powersports"


def test_starting_synonyms_follow_the_form_rules():
    for synonym in TermSynonym.objects.all():
        data = {"term": synonym.term, "canonical": synonym.canonical, "kind": synonym.kind}
        form = TermSynonymForm(data, instance=synonym)
        assert form.is_valid(), (synonym, form.errors)


def test_starting_rows_can_be_renamed_and_keep_their_slug():
    category = Category.objects.get(slug="braking-system")
    form = CategoryForm(category_data(name="Brakes and ABS"), instance=category)
    assert form.is_valid(), form.errors
    form.save()
    category.refresh_from_db()
    assert (category.name, category.slug) == ("Brakes and ABS", "braking-system")


@pytest.mark.parametrize("name", ["fuel SYSTEM", "Fuel-system", "!!!"])
def test_lookalike_or_empty_names_are_rejected(name):
    assert "name" in CategoryForm(category_data(name=name)).errors


def test_database_also_rejects_lookalike_names():
    Tag.objects.create(name="Rider")
    with pytest.raises(IntegrityError):
        Tag.objects.create(name="RIDER")


def test_slugs_stay_unique():
    Tag.objects.create(name="C")
    assert Tag.objects.create(name="C é").slug == "c-e"
    assert Tag.objects.create(name="警告").slug == "tag"
    assert Tag.objects.create(name="燃料").slug == "tag-2"


def test_aliases_are_added_removed_and_deduplicated():
    form = CategoryForm(category_data(aliases="Coolant\ncoolant\n\nRadiator\nCooling"))
    assert form.is_valid(), form.errors
    category = form.save()
    assert [a.name for a in category.aliases.all()] == ["Coolant", "Radiator"]
    form = CategoryForm(category_data(aliases="Radiator\nFan"), instance=category)
    assert form.is_valid(), form.errors
    form.save()
    assert [a.name for a in category.aliases.all()] == ["Fan", "Radiator"]


def test_alias_cannot_point_to_two_categories():
    assert "aliases" in CategoryForm(category_data(aliases="Brakes")).errors
    assert "aliases" in CategoryForm(category_data(aliases="fuel system")).errors
    assert "name" in CategoryForm(category_data(name="Brakes")).errors


def test_vehicle_types_cannot_form_a_loop():
    parent, child = VehicleType.objects.get(name="Powersports"), VehicleType.objects.get(name="ATV")
    form = VehicleTypeForm({"name": "Powersports", "parent": child.pk}, instance=parent)
    assert "parent" in form.errors


@pytest.mark.parametrize(
    ("term", "canonical", "field"),
    [
        ("TEMP", "heat", "term"),  # already defined
        ("Low beam", "low-beam", "canonical"),  # same thing
        ("t", "temp", "canonical"),  # would chain t → temp → temperature
        ("temperature", "heat", "term"),  # would chain temp → temperature → heat
        ("--", "heat", "term"),
    ],
)
def test_synonym_conflicts_are_rejected(term, canonical, field):
    form = TermSynonymForm({"term": term, "canonical": canonical, "kind": "term"})
    assert field in form.errors


def test_create_update_delete_are_audited(client_for, admin):
    client = client_for(admin)
    client.post(reverse("taxonomy:tag_create"), {"name": "Amber", "is_active": "on"})
    tag = Tag.objects.get()
    client.post(reverse("taxonomy:tag_update", args=[tag.pk]), {"name": "Amber", "is_active": "on"})
    client.post(reverse("taxonomy:tag_update", args=[tag.pk]), {"name": "Red", "is_active": "on"})
    client.post(reverse("taxonomy:tag_delete", args=[tag.pk]))
    assert not Tag.objects.exists()
    history = list(AuditLog.objects.order_by("pk").values_list("action", "actor_name"))
    # Saving without changing anything leaves no entry.
    assert history == [("create", "ada"), ("update", "ada"), ("delete", "ada")]
    assert AuditLog.objects.get(action="update").changes == {"Name": ["Amber", "Red"]}


def test_record_in_use_is_not_deleted(client_for, admin):
    powersports = VehicleType.objects.get(name="Powersports")
    url = reverse("taxonomy:vehicletype_delete", args=[powersports.pk])
    response = client_for(admin).post(url, follow=True)
    assert "in use" in response.text
    assert VehicleType.objects.filter(pk=powersports.pk).exists()
    assert not AuditLog.objects.exists()


def test_search_returns_only_the_fragment_for_htmx(client_for, viewer):
    client = client_for(viewer)
    url = reverse("taxonomy:category_list")
    fragment = client.get(url, {"q": "brakes"}, headers={"HX-Request": "true"})
    assert "Braking system" in fragment.text
    assert "Fuel system" not in fragment.text
    assert "<html" not in fragment.text
    assert "HX-Request" in fragment["Vary"]
    restored = client.get(url, headers={"HX-Request": "true", "HX-History-Restore-Request": "true"})
    assert "<html" in restored.text


def test_pagination_keeps_the_search(client_for, viewer):
    for number in range(30):
        Tag.objects.create(name=f"Tag {number}")
    response = client_for(viewer).get(reverse("taxonomy:tag_list"), {"q": "tag"})
    assert len(response.context["object_list"]) == 25
    assert "?q=tag&amp;page=2" in response.text


def test_delete_confirmation_opens_in_the_modal(client_for, admin):
    url = reverse("taxonomy:category_delete", args=[Category.objects.first().pk])
    client = client_for(admin)
    assert "<html" not in client.get(url, headers={"HX-Request": "true"}).text
    assert "<html" in client.get(url).text


def test_names_are_escaped(client_for, admin):
    form = TagForm({"name": "<script>alert(1)</script>"})
    assert form.is_valid()
    form.save()
    text = client_for(admin).get(reverse("taxonomy:tag_list")).text
    assert "<script>alert" not in text
