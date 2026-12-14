from django.contrib.auth.models import AbstractUser


class User(AbstractUser):
    """Custom from the start, because swapping the user model later is painful."""

    class Meta(AbstractUser.Meta):
        ordering = ["username"]

    @property
    def role(self):
        """Name of the user's role group; superusers always count as admin."""
        if self.is_superuser:
            return "admin"
        names = {group.name for group in self.groups.all()}
        return next((r for r in ("admin", "editor", "viewer") if r in names), None)
