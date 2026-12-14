# HMI Icon Library

A Django application for collecting vehicle dashboard icons, matching them to a project's
requirements, and packaging the result. The full specification is in [docs/SPEC.md](docs/SPEC.md).

**Status:** Phase 3 (icon library) of 9. You can upload icons, describe and review them, record their
licences, and search the library. Projects and requirements arrive in Phase 4.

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
| View and export everything except users and the audit log | Yes | Yes | Yes |
| Upload icons, describe, approve and reject them | | Yes | Yes |
| Add and edit concepts, designs, references, licences and sources | | Yes | Yes |
| Bulk upload concepts and icon details from Excel | | Yes | Yes |
| Edit the taxonomy, verify licences, delete anything, manage users, read the audit log | | | Yes |

Admins get every permission in every module automatically. Three safeguards still apply to them:
audit records can't be changed, you can't delete or demote your own account, and only a superuser
can change a superuser.

Roles are defined in [services/roles.py](services/roles.py) and re-applied on every migration, so
change them there and not in the database. There is no email, so a forgotten password is reset by an
admin, or with `manage.py changepassword <username>`.

## Building the library

1. **Upload** files, a folder or a ZIP. SVG, PNG, JPEG, WebP and GIF are accepted. A file that is
   already in the library is reported and changes nothing.
2. **Review** each new icon: say which concept it shows, then approve or reject it. Suggestions come
   from names only and are never applied for you.
3. **Record its licence.** An admin verifies the licence's terms once, then verifies that it really
   covers each icon. Until both are done, the icon isn't cleared for any use.

Tick several icons in the library to do any of this in bulk.

To describe many icons at once, include a CSV, JSON or Excel file with a "File" column in the upload.
The upload page lists its columns. For icons already in the library, export them to Excel, edit the
file, and use **Update from Excel**.

| Limit | |
|---|---|
| One image or details file | 10 MB |
| One ZIP | 200 MB, 20,000 files, 1 GB unpacked |

If an upload is interrupted, open it under **Imports** and choose **Finish it**. This works once the
ZIP itself has arrived; files that hadn't been sent need uploading again.

## Bulk upload from Excel

Categories, vehicle types, tags, synonyms and concepts each have a **Bulk upload** button.

1. Download the blank template, or export the current table and edit that.
2. Upload the `.xlsx` file. A preview shows what each row would do, and nothing is saved yet.
3. Save. Rows with problems are left out and listed.

Existing records are skipped unless you tick **Update records that already exist**. Empty cells
never erase anything. A file can hold up to 500 rows and 5 MB.

## Backups

Back up the database and the `media/` folder together. The folder holds the only copy of every
original file, and deleting an icon deletes its files.

See [docs/architecture.md](docs/architecture.md) for how the code fits together.
