import re

from django.contrib import messages
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.core.exceptions import PermissionDenied
from django.core.files.storage import default_storage
from django.db.models import Count, Q
from django.http import FileResponse, Http404, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View
from django.views.generic import DetailView

from apps.core.bulk import BulkActionView, Page
from apps.core.views import (
    RecordCreateView,
    RecordDeleteView,
    RecordListView,
    RecordMixin,
    RecordUpdateView,
)
from services import assets, families, licensing
from services.asset_import import jobs
from services.suggestions import Suggester

from . import filters, forms, imports
from .models import Asset, AssetVariant, IconConcept, ImportItem, ImportJob

Status = Asset.Status


# ---- concepts ----


class ConceptMixin:
    model = IconConcept
    namespace = "assets"
    url_stem = "concept"
    form_class = forms.ConceptForm


class ConceptListView(ConceptMixin, RecordListView):
    table_template = "assets/_concept_table.html"
    intro = "What symbols mean. Each concept can have several designs, each with its own files."
    search_fields = ("name", "description", "function", "aliases__name", "tags__name")
    filter_class = filters.ConceptFilter
    import_spec = imports.CONCEPTS

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .select_related("category")
            .prefetch_related("aliases", "vehicle_types", "tags")
            .annotate(
                asset_count=Count("variants__assets", distinct=True),
                approved_count=Count(
                    "variants__assets",
                    filter=Q(variants__assets__status=Status.APPROVED),
                    distinct=True,
                ),
            )
        )


class ConceptDetailView(ConceptMixin, RecordMixin, DetailView):
    template_name = "assets/concept_detail.html"

    def get_context_data(self, **kwargs):
        variants = self.object.variants.prefetch_related("assets__assetlicence__licence")
        return super().get_context_data(
            **kwargs, variants=variants, references=self.object.references.all()
        )


class ConceptCreateView(ConceptMixin, RecordCreateView):
    pass


class ConceptUpdateView(ConceptMixin, RecordUpdateView):
    pass


class ConceptDeleteView(ConceptMixin, RecordDeleteView):
    pass


# ---- designs ----


class VariantMixin:
    model = AssetVariant
    namespace = "assets"
    url_stem = "variant"
    form_class = forms.VariantForm


class VariantListView(VariantMixin, RecordListView):
    table_template = "assets/_variant_table.html"
    intro = "The different drawings of each concept. Choosing a concept for an icon adds these."
    search_fields = ("name", "description", "concept__name")
    filter_class = filters.VariantFilter

    def get_queryset(self):
        queryset = super().get_queryset().select_related("concept__category")
        return queryset.annotate(asset_count=Count("assets", distinct=True))


class VariantCreateView(VariantMixin, RecordCreateView):
    pass


class VariantUpdateView(VariantMixin, RecordUpdateView):
    pass


class VariantDeleteView(VariantMixin, RecordDeleteView):
    pass


# ---- assets ----


class AssetMixin:
    model = Asset
    namespace = "assets"
    url_stem = "asset"


class AssetListView(AssetMixin, RecordListView):
    template_name = "assets/asset_list.html"
    results_template = "assets/_asset_results.html"
    intro = "Every icon file in the library."
    search_fields = (
        "name",
        "original_name",
        "description",
        "notes",
        "tags__name",
        "source__name",
        "variant__name",
        "variant__concept__name",
        "variant__concept__function",
        "variant__concept__description",
        "variant__concept__aliases__name",
        "variant__concept__tags__name",
        "variant__concept__category__name",
    )
    filter_class = filters.AssetFilter
    import_spec = imports.ASSETS
    has_create = False
    paginate_by = 48

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .select_related("variant__concept__category", "source", "assetlicence__licence")
            .prefetch_related("vehicle_types", "tags")
        )

    def get_context_data(self, **kwargs):
        active = self.filter_form.active
        context = super().get_context_data(
            **kwargs,
            view_mode=active.get("view", "grid"),
            one_each=active.get("show") == "icons",
            selection_query=self.request.GET.urlencode(),
        )
        families.add_designs(context["object_list"])
        return context


class AssetDetailView(AssetMixin, RecordMixin, DetailView):
    template_name = "assets/asset_detail.html"

    def get_queryset(self):
        return Asset.objects.select_related(
            "variant__concept__category", "source", "assetlicence__licence", "uploaded_by"
        )

    def get_context_data(self, **kwargs):
        uses = [(use.label, licensing.blocked_because(self.object, use)) for use in licensing.Use]
        return super().get_context_data(
            **kwargs,
            uses=uses,
            history=self.object.approvals.all()[:20],
            others=_other_designs(self.object),
        )


def _other_designs(asset):
    others = families.others(asset)
    for design in (asset, *others):
        design.design = families.design_of(design)
    return others


class AssetUpdateView(AssetMixin, RecordUpdateView):
    """Describe one asset. With ?queue=1 it moves on to the next icon awaiting review.

    `follow` in the form means its other designs get the same concept and decision.
    """

    template_name = "assets/asset_form.html"
    form_class = forms.AssetForm

    def get_context_data(self, **kwargs):
        follow = self.request.method != "POST" or "follow" in self.request.POST
        return super().get_context_data(
            **kwargs,
            suggestions=Suggester().suggest(self.object.name),
            others=_other_designs(self.object),
            follow=follow,
            in_queue=self.in_queue,
            waiting=families.count_waiting() if self.in_queue else None,
            skip_url=self._next_url() if self.in_queue else None,
        )

    @property
    def in_queue(self):
        return "queue" in self.request.GET

    def _next_url(self):
        return f"{reverse('assets:review')}?after={self.object.pk}"

    def form_valid(self, form):
        decision = self.request.POST.get("decision")
        if decision and not self.request.user.has_perm("assets.review_asset"):
            raise PermissionDenied
        if decision == Status.APPROVED and not form.cleaned_data["concept"]:
            form.add_error("concept", "Choose what the icon shows before approving it.")
            return self.form_invalid(form)
        follow = "follow" in self.request.POST
        others = assets.Others.FOLLOW if follow else assets.Others.LEAVE
        self.object = assets.save_asset(form, self.request.user, others=others)
        if decision in (Status.APPROVED, Status.REJECTED):
            result = assets.set_status([self.object.pk], decision, self.request.user, follow=follow)
            also = _with_others(result.others)
            messages.success(self.request, f"{self.object} was {decision}{also}.")
        else:
            messages.success(self.request, f"{self.object} was saved.")
        if follow and self.object.concept:
            self._mention_differences()
        return HttpResponseRedirect(
            self._next_url() if self.in_queue else self.object.get_absolute_url()
        )

    def _mention_differences(self):
        for other in families.others(self.object):
            if other.concept and other.concept != self.object.concept:
                messages.warning(
                    self.request,
                    f"Its {families.design_of(other)} design was left alone, because someone chose"
                    f" the concept “{other.concept}” for it.",
                )


class AssetDeleteView(AssetMixin, RecordDeleteView):
    def delete_object(self):
        assets.delete_asset(self.object, self.request.user)


class ReviewQueueView(PermissionRequiredMixin, View):
    """Go to the next icon awaiting review, oldest first, starting again after the last.

    It stops once per icon, at the first of its designs that is waiting.
    """

    permission_required = "assets.change_asset"
    raise_exception = True

    def get(self, request):
        after = request.GET.get("after", "")
        current = int(after) if after.isascii() and after.isdigit() and len(after) < 19 else 0
        following = families.next_waiting(current)
        if following is None:
            messages.info(request, "There is nothing else to review.")
            return HttpResponseRedirect(reverse("assets:asset_list"))
        return HttpResponseRedirect(
            reverse("assets:asset_update", args=[following.pk]) + "?queue=1"
        )


class AssetFileView(PermissionRequiredMixin, View):
    """Serve a stored file to someone allowed to see the library.

    Only the cleaned SVG is ever displayed. The untouched original is download only.
    """

    permission_required = "assets.view_asset"
    raise_exception = True
    policy = "default-src 'none'; style-src 'unsafe-inline'; sandbox"

    def get(self, request, pk, kind):
        asset = get_object_or_404(Asset, pk=pk)
        options = {
            "thumbnail": (asset.thumbnail, "png"),
            "preview": (asset.cleaned or asset.original, asset.format),
            "original": (asset.original, asset.format),
        }
        file, extension = options[kind]
        if not file or not default_storage.exists(file.name):
            raise Http404
        download = kind == "original"
        content_type = {"svg": "image/svg+xml"}.get(extension, f"image/{extension}")
        stem = re.split(r"[\\/]", asset.original_name)[-1].rsplit(".", 1)[0] or "icon"
        return FileResponse(
            file.open("rb"),
            as_attachment=download,
            filename=f"{stem}.{'jpg' if extension == 'jpeg' else extension}",
            content_type="application/octet-stream" if download else content_type,
            headers={
                "Content-Security-Policy": self.policy,
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "private, max-age=3600",
            },
        )


class AssetBulkView(BulkActionView):
    """`follow` in the form means the icons' other designs get the same concept and decision."""

    list_view = AssetListView
    template_name = "assets/bulk_action.html"
    noun = ("icon", "icons")
    permissions = {
        "approved": "assets.review_asset",
        "rejected": "assets.review_asset",
        "pending": "assets.review_asset",
        "verify": "licensing.verify_assetlicence",
        "edit": "assets.change_asset",
        "concepts": "assets.add_iconconcept",
        "group": "assets.change_asset",
        "separate": "assets.change_asset",
        "delete": "assets.delete_asset",
    }
    pages = {
        "edit": Page(
            "Edit the selected icons",
            "Save",
            "Empty fields leave them as they are.",
            forms.BulkEditForm,
        ),
        "concepts": Page(
            "Create concepts from names",
            "Create",
            "Icons that already have a concept are left alone. If a concept with the same name"
            " exists, it is used.",
            forms.NameConceptsForm,
        ),
        "group": Page(
            "Group as one icon",
            "Group",
            "Use this for designs of the same icon, such as its Line and Solid versions. Files"
            " already grouped with them come along. Concepts and approvals don't change.",
        ),
        "separate": Page(
            "Separate from their icons",
            "Separate",
            "Each file becomes an icon of its own, so later decisions about the others won't"
            " include it. Concepts and approvals don't change.",
        ),
        "rejected": Page(
            "Reject the selected icons", "Reject", form_class=forms.RejectForm, danger=True
        ),
        "delete": Page(
            "Delete the selected icons",
            "Delete",
            "Their files are deleted too, and this can't be undone.",
            danger=True,
        ),
    }
    pages_for_everything = {
        "approved": Page(
            "Approve everything found", "Approve", "Icons without a concept are skipped."
        ),
        "pending": Page("Return everything found to review", "Return to review"),
        "verify": Page(
            "Verify the licence of everything found",
            "Verify",
            "You are confirming that the recorded licence covers each of them.",
        ),
    }
    limits = {"concepts": 5000, "group": 20}
    can_follow = {"approved", "rejected", "pending", "edit", "concepts"}

    @property
    def follow(self):
        return "follow" in self.request.POST

    @property
    def others(self):
        return assets.Others.FOLLOW if self.follow else assets.Others.LEAVE

    def also_affected(self, rows):
        if not self.follow or self.action not in self.can_follow:
            return ""
        number = families.count_others(rows)
        what = "concept" if self.action in ("edit", "concepts") else "decision"
        return f"The {what} also goes to their other designs ({number:,})." if number else ""

    def _decide(self, ids, status, comment=""):
        result = assets.set_status(ids, status, self.request.user, comment, follow=self.follow)
        self._report(result, {"pending": "returned to review"}.get(status, status))

    def _report(self, result, done):
        also = _with_others(result.others)
        messages.success(self.request, f"{result.changed:,} {_icons(result.changed)} {done}{also}.")
        if result.skipped:
            messages.warning(
                self.request,
                f"{result.skipped:,} {_icons(result.skipped)} skipped. Choose a concept first.",
            )

    def do_approved(self, ids, form):
        self._decide(ids, Status.APPROVED)

    def do_pending(self, ids, form):
        self._decide(ids, Status.PENDING)

    def do_rejected(self, ids, form):
        self._decide(ids, Status.REJECTED, form.cleaned_data["comment"])

    def do_verify(self, ids, form):
        changed = licensing.verify_assets(ids, self.request.user)
        messages.success(self.request, f"Licence verified for {changed} {_icons(changed)}.")
        ready = Asset.objects.filter(licensing.cleared_for(licensing.Use.INTERNAL), pk__in=ids)
        if left := len(ids) - ready.count():
            messages.warning(
                self.request,
                f"{left} {_icons(left)} skipped, with no licence or one whose terms aren't"
                " verified yet.",
            )

    def do_edit(self, ids, form):
        changed, others = assets.edit_many(
            ids, self.request.user, others=self.others, **form.cleaned_data
        )
        also = f" The concept went to {_designs(others)} too." if others else ""
        messages.success(self.request, f"{changed:,} {_icons(changed)} updated.{also}")

    def do_concepts(self, ids, form):
        approve = form.cleaned_data["approve"]
        if approve and not self.request.user.has_perm("assets.review_asset"):
            raise PermissionDenied
        assigned, created, decision = assets.name_concepts(
            ids,
            form.cleaned_data["category"],
            self.request.user,
            others=self.others,
            approve=approve,
        )
        hint = "" if approve else " Check them, then approve."
        messages.success(
            self.request,
            f"{assigned:,} {_files(assigned)} given a concept; {created:,} new"
            f" {'concept' if created == 1 else 'concepts'} created.{hint}",
        )
        if approve:
            self._report(decision, "approved")

    def do_group(self, ids, form):
        if len(ids) < 2:
            messages.error(self.request, "Select at least two files to group.")
            return
        grouped = families.group(ids, self.request.user)
        messages.success(self.request, f"{grouped} files are now designs of one icon.")

    def do_separate(self, ids, form):
        separated = families.separate(ids, self.request.user)
        messages.success(self.request, f"{separated:,} {_files(separated)} separated.")

    def do_delete(self, ids, form):
        deleted = assets.delete_assets(ids, self.request.user)
        messages.success(self.request, f"{deleted} {_icons(deleted)} deleted.")


def _icons(number):
    return "icon" if number == 1 else "icons"


def _files(number):
    return "file" if number == 1 else "files"


def _designs(number):
    return f"{number:,} other {'design' if number == 1 else 'designs'}"


def _with_others(number):
    return f", along with {_designs(number)}" if number else ""


# ---- uploads ----


class UploadView(PermissionRequiredMixin, View):
    """Start an upload. Without JavaScript the files come with the form and finish at once."""

    permission_required = "assets.add_asset"
    raise_exception = True

    def get(self, request):
        return self._page(forms.ImportJobForm())

    def _page(self, form, status=200):
        return render(
            self.request,
            "assets/upload.html",
            {"form": form, "columns": imports.MANIFEST.columns},
            status=status,
        )

    def post(self, request):
        by_script = request.headers.get("Accept") == "application/json"
        form = forms.ImportJobForm(request.POST)
        files = request.FILES.getlist("files")
        if not form.is_valid():
            if by_script:
                return JsonResponse({"errors": form.errors}, status=400)
            return self._page(form, 400)
        if not files and not by_script:
            form.add_error(None, "Choose at least one file.")
            return self._page(form, 400)
        job = jobs.create_job(form, request.user)
        if by_script:
            return JsonResponse(
                {
                    "files": reverse("assets:import_files", args=[job.pk]),
                    "work": reverse("assets:import_work", args=[job.pk]),
                    "page": job.get_absolute_url(),
                }
            )
        for file in files:
            jobs.add_upload(job, file.name, file, request.user)
        jobs.work_until_finished(job.pk, request.user)
        return HttpResponseRedirect(job.get_absolute_url())


class ImportStepView(PermissionRequiredMixin, View):
    """Steps of an upload in progress. Only the person who started it can continue it."""

    permission_required = "assets.add_asset"
    raise_exception = True
    http_method_names = ["post"]

    def get_job(self):
        return get_object_or_404(ImportJob, pk=self.kwargs["pk"], created_by=self.request.user)


class ImportFilesView(ImportStepView):
    """Receive one batch of files. `paths` carries folders, which browsers strip from names."""

    def post(self, request, pk):
        job = self.get_job()
        files, paths = request.FILES.getlist("files"), request.POST.getlist("paths")
        if len(paths) != len(files):
            paths = [file.name for file in files]
        try:
            for path, file in zip(paths, files, strict=True):
                jobs.add_upload(job, path, file, request.user)
        except jobs.JobClosed:
            return JsonResponse({"error": "This upload has already finished."}, status=409)
        return JsonResponse({"received": len(files)})


class ImportWorkView(ImportStepView):
    def post(self, request, pk):
        job = self.get_job()
        if request.headers.get("Accept") == "application/json":
            return JsonResponse(jobs.work(job.pk, request.user))
        jobs.work_until_finished(job.pk, request.user)
        return HttpResponseRedirect(job.get_absolute_url())


class ImportJobListView(RecordListView):
    model = ImportJob
    namespace = "assets"
    url_stem = "importjob"
    table_template = "assets/_importjob_table.html"
    intro = "Every upload and what happened to each file in it."
    search_fields = ("label", "created_by__username", "source__name", "items__path")
    filter_class = filters.ImportJobFilter
    has_create = False

    def get_queryset(self):
        def count(outcome):
            return Count("items", filter=Q(items__outcome=outcome))

        return (
            super()
            .get_queryset()
            .select_related("created_by", "source", "licence")
            .annotate(
                added=count("added"), duplicates=count("duplicate"), rejected=count("rejected")
            )
        )


class ImportJobDeleteView(RecordDeleteView):
    """Removes the record of an upload. The icons it added stay in the library."""

    model = ImportJob
    namespace = "assets"
    url_stem = "importjob"


class ImportItemListView(RecordListView):
    """One upload: its totals, and every file in it."""

    model = ImportItem
    namespace = "assets"
    url_stem = "importitem"
    template_name = "assets/import_detail.html"
    table_template = "assets/_importitem_table.html"
    search_fields = ("path", "message")
    filter_class = filters.ImportItemFilter
    has_create = False
    paginate_by = 50

    def setup(self, request, *args, **kwargs):
        super().setup(request, *args, **kwargs)
        self.job = ImportJob.objects.filter(pk=kwargs["pk"]).first()

    def get_list_url(self):
        return reverse("assets:importitem_list", args=[self.kwargs["pk"]])

    def get_queryset(self):
        if self.job is None:
            raise Http404
        return super().get_queryset().filter(job=self.job).select_related("asset")

    def get_context_data(self, **kwargs):
        counts = dict(self.job.items.order_by().values_list("outcome").annotate(Count("pk")))
        totals = [
            (outcome, counts[outcome.value])
            for outcome in ImportItem.Outcome
            if outcome.value in counts
        ]
        return super().get_context_data(
            **kwargs,
            job=self.job,
            totals=totals,
            added=counts.get("added", 0),
            automatic=self.job.items.filter(message__contains=assets.AUTOMATIC).count(),
            progress=jobs.progress(self.job),
            can_continue=self.job.status == "open" and self.job.created_by == self.request.user,
        )
