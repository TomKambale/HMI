"""Automated tests."""

from .base import *  # noqa: F403

ALLOWED_HOSTS = ["testserver"]
# Deliberately weak and fast; only ever used for throwaway test accounts.
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
