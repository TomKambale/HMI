"""Projects: details, independence, history and Excel."""

import pytest
from django.urls import reverse

from apps.core.models import AuditLog
from apps.projects import imports
from apps.projects.models import Project
from apps.requirements.models import ProjectRequirement
from apps.taxonomy.models import Category, VehicleType
from services import bulk_import
from tests.factories import ProjectFactory, RequirementFactory, UserFactory
from tests.test_bulk_import import excel

pytestmark = pytest.mark.django_db
CREATE = "/projects/new/"


def test_create_a_project(client_for, editor):
    motorcycle = VehicleType.objects.get(name="Motorcycle")
    data = {
        "name": "Adventure cluster",
        "version": "1.0",
        "vehicle_type": motorcycle.pk,
        "display_width": 800,
        "display_height": 480,
        "target_platform": "lvgl9",
        "is_active": "on",
    }
    response = client_for(editor).post(CREATE, data)
    project = Project.objects.get()
    assert response["Location"] == project.get_absolute_url()
    assert str(project) == "Adventure cluster 1.0"
    assert (project.display_resolution, project.created_by) == ("800 × 480", editor)


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"name": "taken", "version": "1.0"}, "already exists"),
        ({"name": "New", "display_width": 800}, "both the display"),
        ({"name": "New", "display_width": 0, "display_height": 480}, "greater than or equal to 1"),
        ({"name": ""}, "required"),
    ],
)
def test_invalid_projects_are_refused(client_for, editor, data, message):
    ProjectFactory(name="Taken", version="1.0")
    response = client_for(editor).post(CREATE, data)
    assert message in response.text
    assert Project.objects.count() == 1


def test_versions_are_separate_projects(client_for, editor):
    ProjectFactory(name="Cluster", version="1.0")
    client_for(editor).post(CREATE, {"name": "Cluster", "version": "2.0"})
    assert Project.objects.filter(name="Cluster").count() == 2


def test_projects_have_independent_requirements(client_for, viewer):
    first = RequirementFactory(identifier="REQ-1", name="ABS")
    second = RequirementFactory(identifier="REQ-1", name="Horn")  # the same ID is fine
    client = client_for(viewer)
    for mine, other in ((first, second), (second, first)):
        page = client.get(reverse("requirements:requirement_list", args=[mine.project_id]))
        assert list(page.context["object_list"]) == [mine]
        assert other.name not in page.text


def test_overview_counts(client_for, viewer):
    project = ProjectFactory()
    category = Category.objects.first()
    RequirementFactory.create_batch(2, project=project, category=category)
    RequirementFactory(project=project, issues=["vague"])
    RequirementFactory()
    summary = client_for(viewer).get(project.get_absolute_url()).context["summary"]
    assert (summary["total"], summary["attention"]) == (3, 1)
    assert {row["category__name"]: row["total"] for row in summary["by_category"]} == {
        category.name: 2,
        None: 1,
    }


def test_filters_and_search(client_for, viewer):
    motorcycle = VehicleType.objects.get(name="Motorcycle")
    bike = ProjectFactory(name="Bike", vehicle_type=motorcycle, target_platform="lvgl8")
    RequirementFactory(project=bike)
    old = ProjectFactory(name="Old", is_active=False, manufacturer="Acme")
    client = client_for(viewer)
    for query, expected in (
        ({"status": "inactive"}, {old}),
        ({"vehicle_type": motorcycle.pk}, {bike}),
        ({"target_platform": "lvgl8"}, {bike}),
        ({"listed": "some"}, {bike}),
        ({"listed": "none"}, {old}),
        ({"q": "acme"}, {old}),
        ({"q": "motorcycle"}, {bike}),
    ):
        page = client.get(reverse("projects:project_list"), query)
        assert set(page.context["object_list"]) == expected, query


def test_history_holds_only_this_project_and_outlives_deletions(client_for, admin, viewer):
    project, other = ProjectFactory(), ProjectFactory()
    client = client_for(admin)
    for target, name in ((project, "ABS"), (other, "Horn")):
        client.post(reverse("requirements:requirement_create", args=[target.pk]), {"name": name})
    client.post(reverse("requirements:requirement_delete", args=[project.requirements.get().pk]))
    page = client_for(viewer).get(reverse("projects:history_list", args=[project.pk]))
    entries = [(entry.action, entry.object_repr) for entry in page.context["object_list"]]
    assert entries == [("delete", "ABS"), ("create", "ABS")]


def test_vehicle_type_in_use_cannot_be_deleted(client_for, admin):
    vehicle = VehicleType.objects.get(name="Snowmobile")
    ProjectFactory(vehicle_type=vehicle)
    url = reverse("taxonomy:vehicletype_delete", args=[vehicle.pk])
    assert "in use" in client_for(admin).post(url, follow=True).text


def test_deleting_a_project_removes_its_requirements_only(client_for, admin):
    kept = RequirementFactory()
    project = RequirementFactory().project
    client_for(admin).post(reverse("projects:project_delete", args=[project.pk]))
    assert list(ProjectRequirement.objects.all()) == [kept]
    assert AuditLog.objects.filter(action="delete", project_id=project.pk).exists()


def test_projects_from_excel(admin):
    rows, _ = bulk_import.read_file(
        imports.PROJECTS,
        excel(
            ["Project", "Version", "Vehicle type", "Platform", "Display width", "Display height"],
            ["Cluster", "1.0", "Motorcycle", "LVGL 9", 800, 480],
            ["Cluster", "2.0", None, None, None, None],
            ["Half", None, None, None, 800, None],
        ),
    )
    result = bulk_import.run(imports.PROJECTS, rows, admin, update_existing=False, source="p.xlsx")
    assert [str(row.outcome) for row in result.rows] == ["created", "created", "error"]
    first = Project.objects.get(version="1.0")
    assert (first.target_platform, first.created_by) == ("lvgl9", admin)


def test_dashboard_shows_projects(client_for, viewer, db):
    RequirementFactory(project=ProjectFactory(name="Visible"))
    page = client_for(viewer).get("/")
    stats = {stat["label"]: stat["value"] for stat in page.context["stats"]}
    assert (stats["Projects"], stats["Requirements"]) == (1, 1)
    assert "Visible" in page.text
    assert "recent_projects" not in client_for(UserFactory()).get("/").context
