"""Excel layout for projects. Requirements are uploaded inside each project instead."""

from apps.taxonomy.imports import ACTIVE
from apps.taxonomy.models import VehicleType
from services import projects
from services.bulk_import import Column, ImportSpec, choice, related

from .forms import ProjectForm
from .models import Project


def _find(cells):
    return Project.objects.filter(
        name__iexact=cells.get("name", ""), version__iexact=cells.get("version", "")
    ).first()


PROJECTS = ImportSpec(
    form_class=ProjectForm,
    key_field="name",
    also_keyed_by=("version",),
    find=_find,
    save=projects.save_project,
    columns=(
        Column(
            "name",
            "Name",
            "The same name with another version is another project.",
            example="Adventure cluster",
            required=True,
            also_accept=("Project", "Project name"),
        ),
        Column(
            "version",
            "Version",
            "Format the cell as text, or Excel shortens 1.0 to 1.",
            example="1.0",
            also_accept=("Project version",),
        ),
        Column("description", "Description", "What the project is."),
        Column(
            "vehicle_type",
            "Vehicle type",
            "The name of an existing vehicle type.",
            example="Motorcycle",
            convert=related(VehicleType, "vehicle type"),
            export=lambda obj: obj.vehicle_type.name if obj.vehicle_type else "",
        ),
        Column("manufacturer", "Manufacturer", "If there is one.", also_accept=("Make",)),
        Column("vehicle_model", "Model", "If there is one.", also_accept=("Vehicle model",)),
        Column("display_width", "Display width", "In pixels.", example="800"),
        Column("display_height", "Display height", "In pixels.", example="480"),
        Column(
            "target_platform",
            "Target platform",
            "One of: " + ", ".join(Project.Platform.labels) + ".",
            example="LVGL 9",
            also_accept=("Platform",),
            convert=choice(Project.Platform.choices),
            export=lambda obj: obj.get_target_platform_display(),
        ),
        ACTIVE,
    ),
)
