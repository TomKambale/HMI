import factory
from django.utils import timezone

from apps.accounts.models import User
from apps.assets.models import Asset, AssetVariant, IconConcept
from apps.licensing.models import AssetLicence, Licence
from apps.projects.models import Project
from apps.requirements.models import ProjectRequirement
from apps.taxonomy.models import Category
from services.roles import set_role

PASSWORD = "correct-horse-battery"


class UserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = User
        skip_postgeneration_save = True

    username = factory.Sequence(lambda n: f"user{n}")
    password = factory.django.Password(PASSWORD)

    @factory.post_generation
    def role(self, create, extracted, **kwargs):
        if extracted:
            set_role(self, extracted)


class LicenceFactory(factory.django.DjangoModelFactory):
    """A complete record that is ready to be verified."""

    class Meta:
        model = Licence

    name = factory.Sequence(lambda n: f"Test licence {n}")
    url = "https://example.com/licence"
    commercial_use = "yes"
    modification = "yes"
    redistribution = "no"
    attribution_required = "yes"


class ConceptFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = IconConcept

    name = factory.Sequence(lambda n: f"Test concept {n}")
    category = factory.LazyFunction(Category.objects.first)


class VariantFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = AssetVariant

    concept = factory.SubFactory(ConceptFactory)
    name = "Standard"


class AssetFactory(factory.django.DjangoModelFactory):
    """A library record without stored files. Upload something to test files."""

    class Meta:
        model = Asset

    name = factory.Sequence(lambda n: f"Test icon {n}")
    original_name = factory.LazyAttribute(lambda asset: f"{asset.name}.svg")
    sha256 = factory.Sequence(lambda n: f"{n:064x}")
    format = "svg"
    size = 100
    original = factory.LazyAttribute(lambda asset: f"original_assets/{asset.sha256}.svg")


class ProjectFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Project

    name = factory.Sequence(lambda n: f"Test project {n}")


class RequirementFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = ProjectRequirement

    project = factory.SubFactory(ProjectFactory)
    name = factory.Sequence(lambda n: f"Test requirement {n}")
    position = factory.Sequence(lambda n: n)


def verified_fields():
    """What a person's verification records. The database refuses anything less."""
    return {
        "verification_status": "verified",
        "verified_at": timezone.now(),
        "verified_by": UserFactory(),
    }


def license_asset(asset, *, terms_verified=True, link_verified=True, **permissions):
    """Give an asset a licence, verified at both levels unless told otherwise."""
    verified = verified_fields()
    licence = LicenceFactory(**(verified if terms_verified else {}), **permissions)
    AssetLicence.objects.create(asset=asset, licence=licence, **(verified if link_verified else {}))
    return Asset.objects.get(pk=asset.pk)
