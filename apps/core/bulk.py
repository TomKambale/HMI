"""Doing one thing to every selected row of a table."""

from dataclasses import dataclass

from django.contrib import messages
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.http import HttpResponseRedirect, QueryDict
from django.shortcuts import render
from django.views import View


@dataclass(frozen=True)
class Page:
    """Shown before an action that needs more information or a second thought."""

    title: str
    button: str
    text: str = ""
    form_class: type | None = None
    danger: bool = False


class BulkActionView(PermissionRequiredMixin, View):
    """Subclasses add a `do_<action>(ids, form)` method for each action.

    The selection is either a list of ids or "everything matching these filters", which is worked
    out again here. Either way it can only hold records that `list_view` would show.
    """

    raise_exception = True
    http_method_names = ["post"]
    template_name = "core/bulk_action.html"
    list_view = None
    noun = ("record", "records")
    permissions = {}  # action: permission
    pages = {}  # action: Page
    # One click is fine for rows picked by hand, but not for the whole table.
    pages_for_everything = {}
    # For actions that handle records one by one, to keep a request to a sensible length.
    limits = {}

    @property
    def action(self):
        return self.request.POST.get("action", "")

    def has_permission(self):
        permission = self.permissions.get(self.action)
        return bool(permission) and self.request.user.has_perm(permission)

    def post(self, request, **kwargs):
        everything = "everything" in request.POST
        query = request.POST.get("query", "")
        rows = self._rows(query if everything else "")
        back = f"{self._list.get_list_url()}?{QueryDict(query).urlencode()}"
        if not everything:
            ids = [i for i in request.POST.getlist("ids") if i.isascii() and i.isdigit()]
            rows = rows.filter(pk__in=[int(i) for i in ids if len(i) < 19])
        total = rows.count()
        if not total:
            messages.error(request, f"Select at least one {self.noun[0]} first.")
            return HttpResponseRedirect(back)
        if (limit := self.limits.get(self.action)) and total > limit:
            messages.error(request, f"Select up to {limit:,} {self.noun[1]} at a time for this.")
            return HttpResponseRedirect(back)
        page = self.pages.get(self.action)
        if page is None and everything:
            page = self.pages_for_everything.get(self.action)
        form = None
        if page:
            confirmed = "confirm" in request.POST
            if page.form_class:
                form = page.form_class(request.POST if confirmed else None)
            if not confirmed or (form and not form.is_valid()):
                context = {
                    "page": page,
                    "form": form,
                    "action": self.action,
                    "total": total,
                    "affected": self.count(total),
                    "also": self.also_affected(rows),
                    "sample": rows[:24],
                    "ids": request.POST.getlist("ids"),
                    "everything": everything,
                    "query": query,
                    "back": back,
                }
                return render(request, self.template_name, context)
        # Fixed now: the action itself may change what the filters match.
        getattr(self, f"do_{self.action}")(list(rows.values_list("pk", flat=True)), form)
        return HttpResponseRedirect(back)

    def _rows(self, query):
        self._list = self.list_view()
        self._list.setup(self.request, **self.kwargs)
        self._list.request.GET = QueryDict(query)
        return self._list.get_queryset()

    def also_affected(self, rows):
        """A sentence about records that change along with the selected ones, if any."""
        return ""

    def count(self, number):
        return f"{number:,} {self.noun[number != 1]}"
