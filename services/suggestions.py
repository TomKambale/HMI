"""Suggesting which concept an uploaded icon might show.

Suggestions come from names only. They are shown to a person and never applied by themselves.
"""

import re
from dataclasses import dataclass

from rapidfuzz import fuzz, process

from apps.assets.models import ConceptAlias, IconConcept
from apps.core.text import normalise
from apps.taxonomy.models import TermSynonym

MINIMUM_SCORE = 75


@dataclass(frozen=True)
class Suggestion:
    concept: IconConcept
    reason: str


class Suggester:
    """Loads every concept name once, then answers for as many icons as needed."""

    def __init__(self):
        self.synonyms = dict(
            TermSynonym.objects.filter(is_active=True).values_list(
                "normalised_term", "normalised_canonical"
            )
        )
        terms = sorted(self.synonyms, key=len, reverse=True)
        self._pattern = re.compile(r"\b(" + "|".join(map(re.escape, terms)) + r")\b")
        concepts = {concept.pk: concept for concept in IconConcept.objects.filter(is_active=True)}
        self._names = [(self._key(c.name), c) for c in concepts.values()]
        self._names += [
            (self._key(alias.name), concepts[alias.concept_id])
            for alias in ConceptAlias.objects.filter(concept__in=concepts)
        ]

    def _key(self, text):
        text = normalise(text)
        if not self.synonyms:
            return text
        return self._pattern.sub(lambda match: self.synonyms[match[0]], text)

    def suggest(self, name, limit=3):
        key = self._key(name)
        if not key:
            return []
        found = {}
        for known, concept in self._names:
            if known == key:
                found.setdefault(concept.pk, Suggestion(concept, "Same name"))
        close = process.extract(
            key,
            [known for known, _ in self._names],
            scorer=fuzz.token_sort_ratio,
            score_cutoff=MINIMUM_SCORE,
            limit=limit * 3,
        )
        for _, _, position in close:
            concept = self._names[position][1]
            found.setdefault(concept.pk, Suggestion(concept, "Similar name"))
        return list(found.values())[:limit]
