# HMI Icon Library

A Django application for collecting vehicle dashboard icons, matching them to a project's
requirements, and packaging the result. The full specification is in [docs/SPEC.md](docs/SPEC.md).

**Status:** Phase 2 (foundation) of 9. You can log in by role and manage categories, vehicle types,
tags, synonyms, licences, sources and users. Uploading icons arrives in Phase 3.

## Set up

Needs Ubuntu (WSL2 is fine), Python 3.12 and PostgreSQL 16.

```bash
bash setup_wsl.sh                                   # system packages, database, .venv and .env
.venv/bin/pip install -r requirements/dev.txt
.venv/bin/python manage.py migrate                  # tables, roles and starting taxonomy
.venv/bin/python manage.py createsuperuser          # your first account
.venv/bin/python manage.py runserver                # http://localhost:8000
```

If the database can't be reached, run `sudo service postgresql start`.

## Settings

Settings are read from `.env`, which is never committed. [.env.example](.env.example) lists them all.

| Settings module | Used by |
|---|---|
| `config.settings.dev` | `manage.py`, by default |
| `config.settings.test` | pytest |
| `config.settings.production` | the WSGI and ASGI entry points; always has debug off |

## Everyday commands

```bash
.venv/bin/pytest
.venv/bin/ruff check . && .venv/bin/ruff format .
.venv/bin/python manage.py makemigrations && .venv/bin/python manage.py migrate
```

## Roles

| | Viewer | Editor | Admin |
|---|---|---|---|
| View taxonomy, licences and sources | Yes | Yes | Yes |
| Add and edit licences and sources | | Yes | Yes |
| Export taxonomy tables to Excel | Yes | Yes | Yes |
| Everything else, including bulk upload, verifying licences, deleting, users and the audit log | | | Yes |

Admins get every permission in every module automatically. Three safeguards still apply to them:
audit records can't be changed, you can't delete or demote your own account, and only a superuser
can change a superuser.

Roles are defined in [services/roles.py](services/roles.py) and re-applied on every migration, so
change them there and not in the database. There is no email, so a forgotten password is reset by an
admin, or with `manage.py changepassword <username>`.

## Bulk upload

Categories, vehicle types, tags and synonyms each have a **Bulk upload** button.

1. Download the blank template, or export the current table and edit that.
2. Upload the `.xlsx` file. A preview shows what each row would do, and nothing is saved yet.
3. Save. Rows with problems are left out and listed.

Existing records are skipped unless you tick **Update records that already exist**. Empty cells
never erase anything. A file can hold up to 500 rows and 5 MB.

See [docs/architecture.md](docs/architecture.md) for how the code fits together.
