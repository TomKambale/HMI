"""Running an upload.

Single files are handled as they arrive. ZIP and details files become tasks, which `work` moves
forward a few seconds at a time, so thousands of icons never have to fit in one request.
"""

import time
import uuid
from pathlib import PurePosixPath

from django.core.files.storage import default_storage
from django.db import IntegrityError, transaction
from django.db.models import F, Q, Sum

from apps.assets.models import Asset, ImportItem, ImportJob, ImportTask
from apps.licensing.models import AssetLicence
from services import assets, audit, bulk_import

from . import archives, formats, manifests, storage
from .errors import FileRejected
from .names import clean_path, family_key, read_name

Outcome = ImportItem.Outcome
IMAGE_EXTENSIONS = {".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif"}


class JobClosed(Exception):
    """The upload has finished, so nothing more can be added."""


def _manifest_spec():
    from apps.assets.imports import MANIFEST  # the layout lives with the form it fills

    return MANIFEST


@transaction.atomic
def create_job(form, actor):
    form.instance.created_by = actor
    return form.save()


def add_upload(job, path, file, actor):
    """Take one uploaded file of any kind."""
    if job.status != ImportJob.Status.OPEN:
        raise JobClosed
    path = clean_path(path)
    head = file.read(4)
    file.seek(0)
    if archives.is_zip(head) and not manifests.is_candidate(path):
        _queue_archive(job, path, file)
    elif file.size > formats.MAX_FILE_BYTES:
        limit = formats.MAX_FILE_BYTES // 1024 // 1024
        _note(job, path, Outcome.REJECTED, f"The file is larger than {limit} MB.")
    else:
        _Importer(job, actor).add(path, file.read())


def _queue_archive(job, path, file):
    try:
        if file.size > archives.MAX_ARCHIVE_BYTES:
            limit = archives.MAX_ARCHIVE_BYTES // 1024 // 1024
            raise FileRejected(f"The ZIP is larger than {limit} MB.")
        _, entries = archives.open_archive(file)
        if not entries:
            raise FileRejected("The ZIP is empty.")
    except FileRejected as error:
        _note(job, path, Outcome.REJECTED, str(error))
        return
    file.seek(0)
    stored = default_storage.save(f"import_archives/{uuid.uuid4().hex}.zip", file)
    ImportTask.objects.create(
        job=job, kind=ImportTask.Kind.ARCHIVE, name=path, file=stored, total=len(entries)
    )


def _note(job, path, outcome, message="", asset=None):
    ImportItem.objects.create(
        job=job, path=path[:500], outcome=outcome, message=message, asset=asset
    )


class _Importer:
    """Adds files to a job, loading the job's shared details once."""

    def __init__(self, job, actor):
        self.job, self.actor = job, actor
        self.vehicle_types = list(job.vehicle_types.all())
        self.tags = list(job.tags.all())

    def add(self, path, data):
        try:
            if manifests.is_candidate(path):
                self._queue_manifest(path, data)
            else:
                self._add_icon(path, data)
        except FileRejected as error:
            is_image = PurePosixPath(path).suffix.lower() in IMAGE_EXTENSIONS
            outcome = Outcome.REJECTED if is_image or data == b"" else Outcome.IGNORED
            _note(self.job, path, outcome, str(error))

    def _queue_manifest(self, path, data):
        rows = manifests.parse(path, data, _manifest_spec())
        if rows is None:
            _note(self.job, path, Outcome.IGNORED, "It has no column of icon file names.")
            return
        ImportTask.objects.create(
            job=self.job, kind=ImportTask.Kind.MANIFEST, name=path, rows=rows, total=len(rows)
        )

    def _add_icon(self, path, data):
        sha256 = storage.digest(data)
        existing = Asset.objects.filter(sha256=sha256).first()
        if existing is None:
            found = formats.inspect(data)
            try:
                with transaction.atomic():
                    asset = self._create(path, data, sha256, found)
                    inherited = assets.inherit(asset, self.actor)
            except IntegrityError:  # another upload added the same file a moment ago
                existing = Asset.objects.get(sha256=sha256)
            else:
                notes = [*found.warnings, *filter(None, [inherited])]
                _note(self.job, path, Outcome.ADDED, " ".join(notes), asset)
                return
        message = f"Same file as “{existing.name}”, which was not changed."
        _note(self.job, path, Outcome.DUPLICATE, message, existing)

    def _create(self, path, data, sha256, found):
        asset = Asset(
            name=read_name(path).name,
            original_name=path,
            family=family_key(path, self.job.pk),
            sha256=sha256,
            size=len(data),
            format=found.format,
            width=found.width,
            height=found.height,
            view_box=found.view_box,
            has_transparency=found.has_transparency,
            details=found.details,
            warnings=found.warnings,
            was_altered=found.was_altered,
            source=self.job.source,
            uploaded_by=self.actor,
        )
        asset.original.name = storage.store(storage.ORIGINALS, sha256, found.format, data)
        if found.clean_svg:
            asset.cleaned.name = storage.store(storage.CLEANED, sha256, "svg", found.clean_svg)
        if found.thumbnail:
            asset.thumbnail.name = storage.store(storage.THUMBNAILS, sha256, "png", found.thumbnail)
        asset.save()
        if self.vehicle_types:
            asset.vehicle_types.set(self.vehicle_types)
        if self.tags:
            asset.tags.set(self.tags)
        if self.job.licence:
            AssetLicence.objects.create(asset=asset, licence=self.job.licence)
        audit.record(
            self.actor,
            audit.Action.CREATE,
            asset,
            {"File": [None, path], "Import": [None, str(self.job)]},
        )
        return asset


def progress(job):
    totals = job.tasks.aggregate(done=Sum("position"), total=Sum("total"))
    return {
        "done": totals["done"] or 0,
        "total": totals["total"] or 0,
        "finished": job.status == ImportJob.Status.FINISHED,
    }


@transaction.atomic
def work(job_id, actor, seconds=4):
    """Move a job forward, finishing it when nothing is left. Returns its progress.

    The row lock makes a second caller wait, so no file is handled twice. If the process dies,
    this step is undone as a whole and the next call repeats it.
    """
    job = ImportJob.objects.select_for_update().get(pk=job_id)
    deadline = time.monotonic() + seconds
    while job.status == ImportJob.Status.OPEN and time.monotonic() < deadline:
        task = job.tasks.filter(position__lt=F("total")).first()
        if task is None:
            job.status = ImportJob.Status.FINISHED
            job.save()
        elif task.kind == ImportTask.Kind.ARCHIVE:
            _unpack(job, task, actor, deadline)
        else:
            _describe(job, task, actor, deadline)
    return progress(job)


def work_until_finished(job_id, actor):
    while not work(job_id, actor)["finished"]:
        pass


def _unpack(job, task, actor, deadline):
    importer = _Importer(job, actor)
    with task.file.open("rb") as file:
        archive, entries = archives.open_archive(file)
        folder = PurePosixPath(task.name).stem
        for entry in entries[task.position :]:
            path = clean_path(f"{folder}/{entry.filename}")
            try:
                importer.add(path, archives.read_entry(archive, entry))
            except FileRejected as error:
                _note(job, path, Outcome.REJECTED, str(error))
            task.position += 1
            if time.monotonic() > deadline:
                break
    task.save(update_fields=["position"])
    if task.position >= task.total:
        # Every icon in it is now stored on its own.
        transaction.on_commit(lambda path=task.file.name: default_storage.delete(path))


def _describe(job, task, actor, deadline):
    spec = _manifest_spec()
    for row in task.rows[task.position :]:
        if problem := _describe_one(job, task, row, spec, actor):
            _note(job, f"{task.name}, row {row['number']}", Outcome.REJECTED, problem)
        else:
            task.applied += 1
        task.position += 1
        if time.monotonic() > deadline:
            break
    task.save(update_fields=["position", "applied"])
    if task.position >= task.total:
        message = f"Details applied to {task.applied} of {task.total} icons."
        _note(job, task.name, Outcome.DESCRIBED, message)


def _describe_one(job, task, row, spec, actor):
    """Apply one row. Returns what went wrong, or None."""
    name = clean_path(row["cells"][spec.key_field])
    item, problem = _find_item(job, PurePosixPath(task.name).parent, name)
    if problem:
        return problem
    if item.outcome != Outcome.ADDED or item.asset is None:
        return f"“{name}” wasn't added by this upload, so its details were left alone."
    result = bulk_import.import_row(spec, row, item.asset, actor, source=task.name)
    return " ".join(result.errors) or None


def _find_item(job, folder, name):
    """Match beside the details file first, then anywhere in the upload if that's unambiguous."""
    images = job.items.filter(asset__isnull=False).select_related("asset")
    beside = images.filter(path=clean_path(f"{folder}/{name}")).first()
    if beside:
        return beside, None
    found = images.filter(Q(path=name) | Q(path__endswith=f"/{name}"))[:2]
    if not found:
        return None, f"No uploaded icon is called “{name}”."
    if len(found) > 1:
        return None, f"Several uploaded icons are called “{name}”. Include the folder."
    return found[0], None
