from django import forms
from django.contrib.auth.forms import (
    AuthenticationForm,
    PasswordChangeForm,
    SetPasswordForm,
    UserCreationForm,
)

from apps.core.forms import BootstrapFormMixin
from services.roles import ROLE_CHOICES, VIEWER

from .models import User


class LoginForm(BootstrapFormMixin, AuthenticationForm):
    pass


class OwnPasswordForm(BootstrapFormMixin, PasswordChangeForm):
    pass


class UserPasswordForm(BootstrapFormMixin, SetPasswordForm):
    pass


class UserCreateForm(BootstrapFormMixin, UserCreationForm):
    role = forms.ChoiceField(choices=ROLE_CHOICES, initial=VIEWER)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ["username", "first_name", "last_name", "email"]


class UserUpdateForm(BootstrapFormMixin, forms.ModelForm):
    role = forms.ChoiceField(choices=ROLE_CHOICES)

    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "role", "is_active"]

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial["role"] = self.instance.role
        if self.instance.pk == actor.pk:
            for name in ("role", "is_active"):
                self.fields[name].disabled = True
                self.fields[name].help_text = "You can't change this on your own account."
        elif self.instance.is_superuser:
            self.fields["role"].disabled = True
            self.fields["role"].help_text = "Superusers always have full control."
