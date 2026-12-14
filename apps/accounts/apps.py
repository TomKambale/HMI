from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _sync_roles(using, **kwargs):
    from services.roles import sync_roles

    sync_roles(using=using)


class AccountsConfig(AppConfig):
    name = "apps.accounts"

    def ready(self):
        post_migrate.connect(_sync_roles, sender=self, dispatch_uid="accounts.sync_roles")
