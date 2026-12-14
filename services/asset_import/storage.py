"""Content-addressed storage: a file's path is its SHA-256 hash.

Uploaded names never reach the disk, identical files are stored once, and nothing is overwritten.
Uses Django's storage API, so another backend can replace the local disk.
"""

import hashlib

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

ORIGINALS, CLEANED, THUMBNAILS = "original_assets", "cleaned_assets", "thumbnails"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def store(folder, sha256, extension, data):
    """Save bytes and return the path. Reuses the file if it is already there."""
    path = f"{folder}/{sha256[:2]}/{sha256[2:4]}/{sha256}.{extension}"
    if default_storage.exists(path):
        with default_storage.open(path) as existing:
            if existing.read() == data:
                return path
        # Left incomplete by a crash, or drawn by an older version.
        default_storage.delete(path)
    return default_storage.save(path, ContentFile(data))
