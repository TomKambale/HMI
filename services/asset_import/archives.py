"""Reading ZIP files without trusting anything they say about themselves."""

import zipfile
from pathlib import PurePosixPath

from .errors import FileRejected
from .formats import MAX_FILE_BYTES

MAX_ARCHIVE_BYTES = 200 * 1024 * 1024
MAX_ENTRIES = 20_000
MAX_TOTAL_BYTES = 1024 * 1024 * 1024
_IGNORED_NAMES = {".ds_store", "thumbs.db", "desktop.ini"}


def is_zip(head):
    return head.startswith((b"PK\x03\x04", b"PK\x05\x06"))


def open_archive(file):
    """Return (ZipFile, entries worth reading), or raise FileRejected."""
    try:
        archive = zipfile.ZipFile(file)
        entries = [entry for entry in archive.infolist() if _is_wanted(entry)]
    except (zipfile.BadZipFile, NotImplementedError, ValueError) as error:
        raise FileRejected("The ZIP file is damaged and can't be opened.") from error
    if len(entries) > MAX_ENTRIES:
        raise FileRejected(f"The ZIP holds more than {MAX_ENTRIES:,} files.")
    if sum(entry.file_size for entry in entries) > MAX_TOTAL_BYTES:
        raise FileRejected("The ZIP is too large once unpacked.")
    return archive, entries


def _is_wanted(entry):
    path = PurePosixPath(entry.filename)
    return not (entry.is_dir() or "__MACOSX" in path.parts or path.name.lower() in _IGNORED_NAMES)


def read_entry(archive, entry):
    """Read one file into memory, stopping at the limit whatever size the ZIP claims."""
    if entry.flag_bits & 0x1:
        raise FileRejected("The file is password protected.")
    try:
        with archive.open(entry) as stream:
            data = stream.read(MAX_FILE_BYTES + 1)
    except Exception as error:  # zipfile and its decompressors raise many unrelated types
        raise FileRejected("The file is damaged inside the ZIP.") from error
    if len(data) > MAX_FILE_BYTES:
        raise FileRejected(f"The file is larger than {MAX_FILE_BYTES // 1024 // 1024} MB.")
    return data
