import factory

from apps.accounts.models import User
from apps.licensing.models import Licence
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
