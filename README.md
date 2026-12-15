# HMI Icon Library

A Django application for collecting vehicle dashboard icons, matching them to a project's
requirements, and packaging the result. The full specification is in [docs/SPEC.md](docs/SPEC.md).

**Status:** Phase 4 (projects and requirements) of 9. You can build the icon library, create projects
and upload the list of icons each one needs. Matching those lists against the library arrives in
Phase 5.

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
| Create projects, upload requirement lists, edit requirements | | Yes | Yes |
| Add and edit concepts, designs, references, licences and sources | | Yes | Yes |
| Bulk upload projects, concepts, icon details, licences and sources from Excel | | Yes | Yes |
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
   from names only and are never applied for you. Its other designs, such as Solid and Colour, follow.
3. **Record its licence.** An admin verifies the licence's terms once, then verifies that it really
   covers each icon. Until both are done, the icon isn't cleared for any use.

Tick several icons in the library to do any of this in bulk.

### Icons with several designs

Files with the same name in the same pack are designs of one icon. The pack and the design are read
from the folders: `weather-all-svg/line/fog.svg`, `weather-all-svg/solid/fog.svg` and
`weather-color-svg/fog.svg` are Line, Solid and Colour versions of "Fog".

- A concept or a decision on one design applies to the others. Untick the box next to the buttons to
  change one file only. A rejected design, or one with a different concept, is never changed.
- A design uploaded later gets the concept, and the approval if the icon is already approved. The
  upload's page says which files that was, and why any of them still wait.
- Licences, sources and tags are still set per file.
- Wrongly grouped? Use **Separate** or **Group as one icon** in the library.

**To finish a whole pack:** search the library for its folder name, such as `iconpantry-weather`, and
set **Show** to "One file per icon". Look through the icons, tick **All**, choose **Create concepts
from names**, pick a category and tick **Approve them too**.

### Describing many icons from a file

To describe many icons at once, include a CSV, JSON or Excel file with a "File" column in the upload.
The upload page lists its columns. For icons already in the library, export them to Excel, edit the
file, and use **Update from Excel**.

| Limit | |
|---|---|
| One image or details file | 10 MB |
| One ZIP | 200 MB, 20,000 files, 1 GB unpacked |

If an upload is interrupted, open it under **Imports** and choose **Finish it**. This works once the
ZIP itself has arrived; files that hadn't been sent need uploading again.

## Projects and their requirements

1. Create a project. A new version of a dashboard is a project of its own.
2. Choose **Upload list** and give it an Excel (`.xlsx`, first sheet), CSV, JSON or text file, or paste
   the list. One icon name per line is enough. Blank Excel and CSV templates are on that page.
3. Check which column holds what, and what each row will do. Nothing is saved until you choose to.

A list can hold up to 2,000 rows and 5 MB.

- **Uploading a list again** recognises requirements by their ID, or by name if a row has no ID. They
  are left alone unless you tick the box to update them.
- **Rows that can't be used**, such as a repeated ID or a missing name, are left out and listed.
- **Entries worth a look** are saved and marked "Needs attention": an unknown category or vehicle type,
  a name that says nothing ("Warning light"), one that may be several icons ("High/low beam"), or a
  name used twice. Fix them, or mark them as checked.

Each project keeps every list as it was uploaded, and a history of all changes.

## Bulk upload from Excel

Projects, categories, vehicle types, tags, synonyms, concepts, licences and sources each have a
**Bulk upload** button. Licences always arrive unverified.

1. Download the blank template, or export the current table and edit that.
2. Upload the `.xlsx` file. A preview shows what each row would do, and nothing is saved yet.
3. Save. Rows with problems are left out and listed.

Existing records are skipped unless you tick **Update records that already exist**. Empty cells
never erase anything. A file can hold up to 500 rows and 5 MB.

## Backups

Back up the database and the `media/` folder together. The folder holds the only copy of every
original file, and deleting an icon deletes its files.

See [docs/architecture.md](docs/architecture.md) for how the code fits together.
