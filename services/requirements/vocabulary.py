from apps.core.text import normalise
from apps.taxonomy.models import Category, CategoryAlias, VehicleType


class Vocabulary:
    """Active categories (with their other names) and vehicle types, loaded once.

    Only exact names count, ignoring case, punctuation and a plural "s". Anything else is left
    for a person to decide.
    """

    def __init__(self):
        categories = {c.pk: c for c in Category.objects.filter(is_active=True)}
        self.categories = {
            alias.normalised_name: categories[alias.category_id]
            for alias in CategoryAlias.objects.filter(category__in=categories)
        } | {category.normalised_name: category for category in categories.values()}
        self.vehicle_types = {
            vehicle.normalised_name: vehicle
            for vehicle in VehicleType.objects.filter(is_active=True)
        }

    def category(self, text):
        return self._find(self.categories, text)

    def vehicle_type(self, text):
        return self._find(self.vehicle_types, text)

    @staticmethod
    def _find(known, text):
        key = normalise(text)
        return known.get(key) or known.get(key.removesuffix("s")) or known.get(f"{key}s")
