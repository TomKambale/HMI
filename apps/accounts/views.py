from django.contrib import messages
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.contrib.auth.views import LoginView, PasswordChangeView
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse, reverse_lazy
from django.views.generic import FormView

from apps.core.views import RecordCreateView, RecordDeleteView, RecordListView, RecordUpdateView
from services import users

from .filters import UserFilter
from .forms import LoginForm, OwnPasswordForm, UserCreateForm, UserPasswordForm, UserUpdateForm
from .models import User


class SignInView(LoginView):
    authentication_form = LoginForm
    redirect_authenticated_user = True


class OwnPasswordView(PasswordChangeView):
    form_class = OwnPasswordForm
    template_name = "accounts/password.html"
    success_url = reverse_lazy("core:dashboard")
    extra_context = {"heading": "Change your password"}

    def form_valid(self, form):
        messages.success(self.request, "Your password was changed.")
        return super().form_valid(form)


class UserMixin:
    model = User
    namespace = "accounts"
    url_stem = "user"


class UserListView(UserMixin, RecordListView):
    table_template = "accounts/_user_table.html"
    intro = "Deactivate an account to block its login but keep it linked to its history."
    search_fields = ("username", "first_name", "last_name", "email")
    filter_class = UserFilter

    def get_queryset(self):
        return super().get_queryset().prefetch_related("groups")


class UserCreateView(UserMixin, RecordCreateView):
    form_class = UserCreateForm

    def save(self, form):
        return users.create_user(form, self.request.user)


class UserUpdateView(UserMixin, RecordUpdateView):
    form_class = UserUpdateForm

    def get_object(self, queryset=None):
        user = super().get_object(queryset)
        users.check_can_manage(self.request.user, user)
        return user

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "actor": self.request.user}

    def save(self, form):
        return users.update_user(form, self.request.user)


class UserDeleteView(UserMixin, RecordDeleteView):
    def delete_object(self):
        users.delete_user(self.object, self.request.user)


class UserPasswordView(PermissionRequiredMixin, FormView):
    """An admin sets someone else's password. No email delivery is assumed."""

    permission_required = "accounts.change_user"
    raise_exception = True
    form_class = UserPasswordForm
    template_name = "accounts/password.html"

    def dispatch(self, request, *args, **kwargs):
        self.target = get_object_or_404(User, pk=kwargs["pk"])
        if request.user.has_perm(self.permission_required):
            users.check_can_manage(request.user, self.target)
            if self.target == request.user:
                return HttpResponseRedirect(reverse("accounts:password_change"))
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "user": self.target}

    def get_context_data(self, **kwargs):
        return super().get_context_data(**kwargs, heading=f"Set password for {self.target}")

    def form_valid(self, form):
        users.set_password(form, self.request.user)
        messages.success(self.request, f"The password for {self.target} was set.")
        return HttpResponseRedirect(reverse("accounts:user_list"))
