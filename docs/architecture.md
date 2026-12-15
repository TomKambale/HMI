# Architecture

## Layers

Templates → views and forms → `services/` → models → PostgreSQL

- **Views** check permissions, call one service and choose a template.
- **Services** hold the rules, run in a transaction and write the audit log.
- **Models** hold data and constraints. They never import services.

Simple record types share the base views in `apps/core/views.py`. To add one, set the model, URL
names, `search_fields`, `filter_class` and table template on a subclass. Every table must have search
and filters; a test fails if one doesn't. Admins get access automatically, and viewer and editor
permissions go in `services/roles.py`.

## Bulk upload

- `services/spreadsheets.py` reads and writes `.xlsx` files and refuses unsafe or oversized ones.
- `services/bulk_import.py` runs an import for any record type.
- An `ImportSpec`, such as those in `apps/taxonomy/imports.py`, lists a record type's columns. Set it
  as `import_spec` on the list view, and add the URLs from `bulk_views()`.

Each row goes through the same form as the edit page, so both follow the same rules. The preview runs
the real import in a transaction and rolls it back. Confirming runs it again against the current
data, so the result can differ if someone made changes in between.

## Apps

| App | Holds |
|---|---|
| `core` | Dashboard, audit log, shared base models, forms and views |
| `accounts` | Custom user model, login, user management |
| `taxonomy` | Category and its aliases, VehicleType, Tag, TermSynonym |
| `licensing` | Licence, AssetSource, AssetLicence |
| `assets` | IconConcept and its aliases, AssetVariant (shown as "design"), Asset, ApprovalRecord, ImportJob, ImportTask, ImportItem |
| `projects` | Project |
| `requirements` | ProjectRequirement, RequirementImport |
| `references` | OEMReference: citations only, never the documents or their artwork |

Each later phase adds the apps it needs.

## The icon library

A **concept** is what a symbol means, a **design** is one drawing of it, and an **asset** is one file.
An asset has no design until a person says what it shows, and the database refuses to approve it
before that. Changing what an approved asset shows sends it back to review.

### Designs of one icon

`Asset.family` holds the same text for every file that is a design of one icon. `names.family_key`
builds it from the path: the pack's folders without words such as "line", "svg" or "all", then the
icon's name. If no folder names a pack, only files from the same upload can match. People can correct
the groups. `services/families.py` answers which files belong together, and `services/assets.py`
applies these rules:

- A concept goes to the other designs that have none, or that had the same one as the chosen file.
- A decision goes to the other designs with the same concept that were at the same stage. Rejecting an
  approved file affects that file only.
- A design uploaded later is approved by itself only if its approved siblings agree on the concept,
  none was rejected, the file has no warnings, it isn't a second drawing of the same design, and the
  uploader may approve. Otherwise it waits.
- Rows in Excel and details files only fill in missing concepts. They never approve anything.
- Licences never spread, because each file's licence has to be checked.

The same file is stored once, so if two icons share a drawing, it belongs to whichever came first.

**For the matching phase:** each project will have a preferred design, which can be changed for a
single icon. Having several approved designs doesn't make a match ambiguous; only an icon without the
preferred design asks for a choice.

### Uploading

`services/asset_import/` handles files. `formats.py` has a registry of formats, so supporting another
one means adding a handler there.

- The format is decided by the content, never by the file name.
- Files are stored under their SHA-256, so the same file can't be stored twice or overwritten.
- Each SVG is kept exactly as it arrived, next to a cleaned copy built from a list of allowed elements
  and attributes. Only the cleaned copy is ever displayed. The original is download-only.
- The browser sends files in small batches. ZIP and details files become tasks that run a few seconds
  per request and remember their position, so no background worker is needed. A ZIP is deleted once
  it has been unpacked.

In a load test on a development machine, 6,952 SVG files in one ZIP took about three minutes. With
those in the library, pages and searches took under a second and a full Excel export about four.

### Licences

Two separate checks are needed: the licence's terms are recorded correctly, and the licence covers
this icon. `services/licensing.py` then decides whether an asset is cleared for internal use,
production dashboards or redistribution. Unknown permissions never count as yes, and OEM references
are cleared for internal use at most. Approval and licensing are independent.

## Requirement lists

`services/requirements/` reads a list into rows of text, guesses the heading row and columns, and
stores that as an open `RequirementImport`. `imports.plan` then works out what each row would do. The
preview shows the plan, and saving makes a fresh plan and stores it in a few queries. Saving is
refused if the column settings have changed since the preview was shown.

- Categories and vehicle types are only recognised by their exact names, ignoring case, punctuation
  and a plural "s". Anything else keeps the text as written and waits for a person.
- Requirements without a vehicle type use the project's.
- Files keep their rows even when columns aren't used, so the original list is never lost.
- Audit records carry the project's number, which is how a project's history is found.

Requirement lists don't use `bulk_import.py`, because they come in any layout from outside. Reading CSV,
JSON and text is shared with icon details files through `services/text_tables.py`.

Actions on selected rows, in any table, extend `BulkActionView` in `apps/core/bulk.py`.

## Data rules

- **Names ignore case, spacing and punctuation.** "Fuel-system" and "fuel SYSTEM" are the same
  category. `apps/core/text.py` defines this, and the database enforces it.
- **Slugs never change**, even after a rename, because package folders will use them.
- **Starting taxonomy is ordinary data**, loaded once by a migration. Edits are never overwritten.
- **Synonyms can't chain.** If "temp" means "temperature", nothing may be defined as "temp".
- **Licence permissions start as Unknown.** No licences or sources are supplied.
- **Verifying a licence is a manual step** that needs every permission answered, plus a URL or
  supporting documentation. Editing the terms removes the verification.
- **The audit log is append-only in application code.** Someone with direct database access could
  still change it.

## Security

- Every page needs a login unless it is explicitly marked public; only the login page is.
- The content security policy allows local files only, with no inline scripts or styles. Put
  JavaScript in `static/js/` and CSS in `static/css/`, not in templates.
- Uploaded files are served through a permission check, with a policy that blocks scripts. There is no
  public media URL, and the web server must not expose `media/`.
- Before going live: limit login attempts, and allow request bodies of at least 200 MB on the web
  server so large ZIPs get through.
- HTMX's page cache is off, so pages don't stay in browser storage after logout.

## Frontend files

These are copied into `static/vendor/` from the npm registry, with checksums verified. Only the
source-map references were removed.

| Library | Version | Licence |
|---|---|---|
| Bootstrap | 5.3.9 | MIT |
| Bootstrap Icons | 1.13.2 | MIT |
| HTMX | 2.0.11 | 0BSD |

## URLs

| Path | Purpose |
|---|---|
| `/` | Dashboard |
| `/accounts/` | Login, own password, users |
| `/taxonomy/` | Categories, vehicle types, tags, synonyms |
| `/projects/` | Projects, requirements, requirement uploads, history |
| `/library/` | Icons, uploads, imports, concepts, designs |
| `/references/` | Citations |
| `/licensing/` | Licences and sources |
| `/audit/` | Audit log |
