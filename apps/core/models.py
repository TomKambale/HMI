from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.db import models
from django.utils.text import slugify

from .text import normalise


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class NamedModel(TimeStampedModel):
    """A record identified by its name, ignoring case, spacing and punctuation.

    The slug is set once and survives renames, because it ends up in package paths.
    """

    name = models.CharField(max_length=120)
    normalised_name = models.CharField(max_length=140, unique=True, editable=False)
    slug = models.SlugField(max_length=140, unique=True, editable=False)
    is_active = models.BooleanField("active", default=True)

    class Meta:
        abstract = True

    def __str__(self):
        return self.name

    def save(self, **kwargs):
        self.normalised_name = normalise(self.name)
        if not self.slug:
            self.slug = self._unique_slug()
        super().save(**kwargs)

    def _unique_slug(self):
        base = slugify(self.name)[:120] or self._meta.model_name
        slug, number = base, 2
        while type(self)._default_manager.filter(slug=slug).exists():
            slug, number = f"{base}-{number}", number + 1
        return slug


class AppendOnlyError(RuntimeError):
    """Raised when code tries to change or remove a history record."""


class AppendOnlyQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise AppendOnlyError("Audit records cannot be changed.")

    def delete(self):
        raise AppendOnlyError("Audit records cannot be deleted.")


class AuditLog(models.Model):
    """Who did what, and when. Written only through services.audit."""

    class Action(models.TextChoices):
        CREATE = "create", "Created"
        UPDATE = "update", "Updated"
        DELETE = "delete", "Deleted"
        VERIFY = "verify", "Verified"
        UNVERIFY = "unverify", "Verification removed"
        PASSWORD = "password", "Password set"
        APPROVE = "approve", "Approved"
        REJECT = "reject", "Rejected"
        REOPEN = "reopen", "Returned to review"
        IMPORT = "import", "Imported"

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+"
    )
    # Names are copied so history stays readable after records are removed.
    actor_name = models.CharField(max_length=150)
    action = models.CharField(max_length=20, choices=Action)
    content_type = models.ForeignKey(ContentType, on_delete=models.PROTECT, related_name="+")
    object_id = models.PositiveBigIntegerField()
    object_repr = models.CharField(max_length=200)
    changes = models.JSONField(default=dict, blank=True)
    # The project this belongs to, if any. Not a foreign key, so it outlives the project.
    project_id = models.PositiveBigIntegerField(null=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-pk"]
        default_permissions = ("view",)
        verbose_name = "audit record"
        indexes = [
            models.Index(fields=["-created_at", "-id"]),
            models.Index(fields=["content_type", "object_id"]),
            models.Index(fields=["project_id", "-created_at", "-id"]),
        ]

    def __str__(self):
        return f"{self.actor_name}: {self.get_action_display()} {self.object_repr}"

    def save(self, **kwargs):
        if not self._state.adding:
            raise AppendOnlyError("Audit records cannot be changed.")
        super().save(**kwargs)

    def delete(self, **kwargs):
        raise AppendOnlyError("Audit records cannot be deleted.")
