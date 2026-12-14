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
| `licensing` | Licence, AssetSource |

Each later phase adds the apps it needs.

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
| `/licensing/` | Licences and sources |
| `/audit/` | Audit log |
