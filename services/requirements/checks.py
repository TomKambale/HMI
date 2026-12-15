"""Spotting entries that are valid but unclear. Nothing here blocks or changes a requirement."""

import re

from apps.core.text import normalise
from apps.requirements.models import ProjectRequirement

Issue = ProjectRequirement.Issue

# A name made only of these says nothing about what the icon shows.
_VAGUE_WORDS = set(
    "active alert error fault icon indicator lamp light message misc na new off ok on other signal"
    " status symbol tbc tbd tell tale telltale unknown warning".split()
)
# "High/low beam" and "Horn or siren", but not "A/C" or "km/h".
_SEVERAL = re.compile(r"[^\W\d_]{3,}\s*/\s*[^\W\d_]{3,}|[,;]|\bor\b", re.IGNORECASE)


def find_issues(requirement):
    issues = []
    if all(word in _VAGUE_WORDS or word.isdigit() for word in normalise(requirement.name).split()):
        issues.append(Issue.VAGUE)
    if _SEVERAL.search(requirement.name):
        issues.append(Issue.SEVERAL)
    if requirement.category_as_written and requirement.category_id is None:
        issues.append(Issue.CATEGORY)
    if requirement.vehicle_type_as_written and requirement.vehicle_type_id is None:
        issues.append(Issue.VEHICLE_TYPE)
    return [issue.value for issue in issues]


def recheck(requirement):
    """Update the issues. A new one needs looking at even if the old ones were accepted."""
    issues = find_issues(requirement)
    if set(issues) - set(requirement.issues):
        requirement.is_checked = False
    requirement.issues = issues
