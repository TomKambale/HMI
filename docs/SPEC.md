# CLAUDE CODE MASTER PROMPT
# Vehicle HMI Icon Library, Requirements Matching and Project Compilation Platform

## 1. Your role

Act as a senior Python full-stack developer, software architect, database engineer, UI/UX designer, and embedded systems developer.

Your task is to design and build a production-oriented **Vehicle HMI Icon Library and Project Asset Compilation Platform**.

The platform will manage, organise, search, match, and compile dashboard icons for automotive, motorcycle, powersports, and electric vehicle projects.

This is not simply an icon gallery or file storage application.

It is an intelligent asset management system that allows me to:

1. Upload and maintain a central library of vehicle HMI icon assets.
2. Define the icons required for a particular dashboard project.
3. Automatically search the available library for matching icons.
4. Compile available matches into a project-specific collection.
5. Generate reports showing available, missing, ambiguous, and unverified icons.
6. Focus subsequent asset research exclusively on missing icons.
7. Upload newly acquired assets and rerun the matching process.

The objective is to reduce manual searching and make dashboard asset preparation systematic, repeatable, and efficient.

---

# 0. Decisions already made

- Workspace: a new, empty project. Nothing to migrate.
- Framework: Django (latest stable), Python 3.12 virtualenv in `.venv`.
- Database: PostgreSQL from the start (runs locally in WSL2). No SQLite phase.
- Styling: Bootstrap 5 loaded locally from static files. No Node/npm build step.
- Interactivity: HTMX + small vanilla JS. Alpine.js only if clearly needed.
- Matching: no external AI/LLM or embedding APIs. Use normalisation, synonym tables, and fuzzy string matching (e.g. rapidfuzz).
- Background tasks: none initially; run imports synchronously. Revisit only if real imports are too slow.
- Users: single-tenant. Roles: admin, editor (upload/review), viewer (read/export).
- Tests: pytest + pytest-django.

---

# 2. Important development environment and technology preferences

My projects use Python for the backend and HTML templates for the frontend.

**Follow this development approach. Do not introduce React, Next.js, Vue, Angular, or a separate frontend application unless there is a compelling technical reason and I explicitly approve it.**

Use a Python-centric, server-rendered architecture.

### Preferred stack

**Backend**
- Python 3.
- Django as the preferred web framework.
- Django ORM.
- Django Forms and ModelForms.
- Django REST Framework only where API endpoints are genuinely useful.

**Frontend**
- Django HTML templates.
- HTML5.
- CSS3.
- JavaScript.
- Bootstrap 5 or Tailwind CSS, choosing one consistent styling approach.
- HTMX where it improves interactive server-rendered workflows.
- Alpine.js only where lightweight client-side state is useful.

**Database**
- PostgreSQL for production.
- SQLite may be used for initial local development if appropriate.

**Asset storage**
- Local filesystem during development.
- A storage abstraction that can later support S3-compatible object storage.

**Additional tools**
- Pillow for image processing.
- Appropriate SVG sanitisation and validation libraries.
- Pandas and/or OpenPyXL for spreadsheet processing where appropriate.
- Python standard libraries for CSV, JSON, hashing, and archive processing.
- Background task processing for large imports and exports where justified.

### Architectural principles

- Server-rendered pages should be the default.
- Business logic belongs in Python services, not HTML templates.
- Keep views thin.
- Use Django forms for validation and user input.
- Use reusable templates and template partials.
- Use JavaScript for focused interactions rather than recreating the entire frontend in JavaScript.
- Use HTMX for dynamic table updates, filtering, and partial page refreshes where useful.
- Keep the application modular.
- Do not introduce unnecessary infrastructure.
- Avoid unnecessary APIs and frontend build complexity.

If the workspace already contains a working Flask, FastAPI, or other Python implementation, inspect it and determine whether preserving it is more sensible than migrating to Django.

Do not rewrite an existing project without justification.

---

# 3. Core product concept

The application has two primary workflows.

### Workflow A: Build and maintain the icon library

Find icon assets → Upload files → Extract and index icons → Categorise → Store metadata → Manage licences.

### Workflow B: Prepare a dashboard project

Create project → Upload required icon list → Match against library → Review matches → Compile available icons → Generate availability report → Find missing icons → Upload new assets → Reconcile requirements.

These workflows must work together.

The central library should grow over time, and every project should benefit from assets already collected for previous projects.

Do not assume that any particular icon collection exists initially.

I will independently find and upload files containing the icon assets I want to use.

The application must work with an empty library initially and allow me to build it progressively.

---

# 4. Main application modules

## A. Dashboard

Display real database information:

- Total assets in the library.
- Total conceptual icons.
- Total categories.
- Total projects.
- Total requirements processed.
- Number of approved assets.
- Number of unverified assets.
- Assets awaiting review.
- Projects with missing icons.
- Recently uploaded assets.
- Recently created projects.
- Recent compilation activity.

Provide shortcuts to:
- Upload assets.
- Browse the library.
- Create a project.
- Upload project requirements.
- View missing icons.
- Review imports.

Use reusable Django template components and partials.

Do not hardcode dashboard statistics.

## B. Central Icon Asset Library

This is the central repository.

Allow me to upload assets from sources I independently find.

Support:
- Individual uploads.
- Bulk uploads.
- Drag-and-drop.
- File-picker uploads.
- Folder uploads where browser support permits.
- ZIP archives containing nested folders.
- JSON metadata and manifests.

### Supported formats

At minimum:
- SVG.
- PNG.
- JPG/JPEG.
- WebP.
- GIF for suitable previews.
- CSV.
- JSON.
- ZIP archives.

Support additional formats through an extensible import mechanism.

### Import processing

When files are uploaded:

1. Validate file type and contents.
2. Identify actual formats.
3. Extract available metadata.
4. Generate thumbnails.
5. Detect duplicates using file hashes.
6. Extract SVG properties where applicable.
7. Identify dimensions and viewBox information.
8. Identify available colours and stroke information.
9. Suggest likely icon concepts based on filenames and metadata.
10. Allow users to review and correct metadata.
11. Save the original asset and associated metadata.

Do not automatically assign definitive meanings to ambiguous icons.

Never silently overwrite existing assets.

## C. Asset organisation

Organise assets by:
- Icon name.
- Description.
- Category.
- Vehicle type.
- Function.
- Tags.
- File format.
- Source.
- Licence.
- Approval status.

Provide:
- Search.
- Filtering.
- Sorting.
- Pagination.
- Grid and list views.

The interface should remain responsive with thousands of assets.

## D. Icon concepts and variants

Maintain a distinction between:

- Icon concept: the vehicle function or dashboard symbol.
- Asset: the actual uploaded image or vector file.
- Variant: an alternative design or version.

For example, ABS Warning may have:
- Motorcycle-specific SVG.
- Automotive SVG.
- Monochrome SVG.
- Red warning variant.
- PNG export.
- High-resolution variant.

Allow multiple assets and variants to belong to the same concept.

Do not treat different filenames as proof of different concepts.

---

# 5. Project Management

Allow multiple independent dashboard projects.

Examples:
- Motorcycle dashboard.
- Adventure motorcycle instrument cluster.
- Automotive instrument cluster.
- EV dashboard.
- ATV dashboard.
- Custom embedded HMI project.

Each project should contain:
- Project name.
- Description.
- Vehicle type.
- Manufacturer, where applicable.
- Model, where applicable.
- Project version.
- Display resolution.
- Target platform, such as LVGL.
- Required icon list.
- Matching results.
- Compiled asset collection.
- Availability reports.
- Project history.

Projects must have independent requirements and compilation results.

The central library remains shared across projects.

---

# 6. Project Requirements Upload

Allow me to upload a list of icons required for a specific project.

### Supported input formats

- CSV.
- XLSX.
- JSON.
- TXT.

Also provide manual requirement creation.

### Example requirements

| Requirement ID | Required Icon | Category | Vehicle Type | Notes |
|---|---|---|---|---|
| REQ-001 | Check Engine | Engine | Motorcycle | Engine fault |
| REQ-002 | Oil Pressure | Engine | Motorcycle | Low oil pressure |
| REQ-003 | ABS Warning | Brakes | Motorcycle | ABS fault |
| REQ-004 | Neutral Indicator | Transmission | Motorcycle | Gear position |
| REQ-005 | Side Stand | Motorcycle | Motorcycle | Side stand status |
| REQ-006 | High Beam | Lighting | Motorcycle | Headlight status |
| REQ-007 | Low Fuel | Fuel | Motorcycle | Fuel reserve |
| REQ-008 | Coolant Temperature | Engine | Motorcycle | Overheating |
| REQ-009 | Battery Warning | Electrical | Motorcycle | Charging fault |
| REQ-010 | Traction Control | Safety | Motorcycle | Traction control status |

This is illustrative, not a fixed list.

### Import workflow

1. Detect file format.
2. Read its contents.
3. Identify headings.
4. Allow column mapping where required.
5. Extract icon names and descriptions.
6. Extract available categories and vehicle types.
7. Validate entries.
8. Detect duplicate requirements.
9. Flag incomplete or ambiguous entries.
10. Show an import preview.
11. Allow confirmation before saving.

Optional columns must not be mandatory.

A simple text file containing only icon names must be accepted.

Provide downloadable CSV and XLSX requirement templates.

---

# 7. Intelligent Icon Matching Engine

This is the core business logic.

After requirements are imported, automatically search the central library for potential matches.

Consider:
- Exact icon name.
- Alternative names.
- Synonyms.
- Descriptions.
- Tags.
- Category.
- Vehicle applicability.
- Icon function.
- Asset metadata.
- User-confirmed mappings from previous projects.

### Matching levels

**Level 1: Exact matching**
- Exact names.
- Explicit mappings.
- Requirement identifiers where applicable.

**Level 2: Normalised matching**
- Capitalisation.
- Punctuation.
- Spacing.
- Singular/plural variations.
- Abbreviations.

**Level 3: Semantic matching**
- Synonyms.
- Alternative terminology.
- Descriptions.
- Functional similarity.
- Vehicle-specific terminology.

**Level 4: Human review**
- Display ambiguous matches.
- Allow selection or rejection.
- Allow users to confirm mappings.
- Allow users to mark requirements as having no suitable asset.

### Matching confidence

Classify results as:
- Exact match.
- High confidence.
- Possible match.
- Ambiguous match.
- No match.

Numerical confidence scores may be provided, but must be described as algorithmic estimates.

Do not treat visual or semantic similarity as proof of functional equivalence.

A motorcycle ABS indicator and a generic automotive brake warning must not automatically be treated as interchangeable.

One requirement may have several candidates.

One conceptual icon may satisfy differently worded requirements where functionally appropriate.

Preserve user-confirmed mappings for future projects.

Implement the matching engine in independent Python service modules, not directly inside Django views.

---

# 8. Project Matching Results

Present results in a project-specific interface.

### Available

A suitable, verified match exists.

Display:
- Requirement.
- Matched concept.
- Selected asset preview.
- Filename.
- Format.
- Category.
- Vehicle applicability.
- Matching method.
- Licence status.

### Possible matches

Candidate assets exist, but need user confirmation.

### Ambiguous

Multiple candidates exist or functional equivalence is uncertain.

Require review.

### Missing

No suitable asset exists.

These are the assets the user needs to find and upload.

### Restricted or unverified

An asset may exist, but its licence or approval status prevents unrestricted use.

Never classify it as production-ready by default.

Provide dedicated views for each group.

Use Django template partials and HTMX where appropriate for reviewing and updating matches without unnecessary full-page reloads.

---

# 9. Project Asset Compilation

Allow the user to compile selected assets into a project-specific package.

The compilation service should:

1. Retrieve selected assets.
2. Include only approved or explicitly authorised selections.
3. Preserve original files.
4. Create a project-specific directory structure.
5. Use configurable filenames.
6. Include metadata.
7. Generate a project manifest.
8. Include licensing and attribution information.
9. Generate a compilation summary.
10. Provide a downloadable archive.

### Example structure

```text
project-name/
├── assets/
│   ├── engine/
│   ├── brakes/
│   ├── lighting/
│   └── electrical/
├── manifest/
│   ├── project_manifest.json
│   ├── requirements.csv
│   ├── matching_results.csv
│   └── missing_icons.csv
├── licensing/
│   └── licence_report.csv
└── README.md
```

Allow the user to configure the export structure.

Avoid duplicate copies in the central library.

The project compilation should reference the original library assets.

---

# 10. Availability and Missing Icons Reports

This is one of the most important features.

Generate reports showing exactly what is available and what remains missing.

### Project summary

Display:
- Total requirements.
- Available.
- Possible matches.
- Ambiguous.
- Missing.
- Restricted.
- Unverified.
- Percentage coverage.

Calculate coverage using confirmed suitable matches only.

Do not count ambiguous, restricted, or unverified matches as confirmed coverage.

### Available report

Include:
- Requirement ID.
- Required icon.
- Matched concept.
- Selected filename.
- Format.
- Category.
- Confidence.
- Licence status.

### Missing report

Include:
- Requirement ID.
- Required icon.
- Category.
- Description.
- Vehicle type.
- Suggested search keywords.
- Notes.

### Ambiguous report

Include:
- Requirement.
- Candidate assets.
- Confidence.
- Reason for ambiguity.
- Required review action.

### Licence exceptions report

Show assets that exist but are not approved for the intended use.

### Export formats

Support:
- CSV.
- XLSX.
- PDF.

### Missing-icon research workflow

Provide a dedicated Missing Icons page.

Allow users to:
- Search for a missing icon.
- Copy its name.
- Copy suggested search keywords.
- Export the missing list.
- Mark an icon as found externally.
- Upload newly acquired files.
- Associate uploaded assets with missing requirements.
- Rerun matching.

Once a suitable asset is uploaded and approved, the requirement should move to Available after rematching.

The user must not recreate the project or re-upload requirements.

---

# 11. Reconciliation and incremental updates

Support an ongoing process:

1. Create a project.
2. Upload requirements.
3. Match against the library.
4. Compile available assets.
5. Export the missing report.
6. Find missing icons externally.
7. Upload new assets.
8. Process and review uploads.
9. Rerun matching.
10. Update availability reports.
11. Recompile.

Preserve:
- Original requirements.
- Previous matching results.
- User-confirmed selections.
- Compilation history.
- Previous reports.

Track status changes.

When a new asset is uploaded, identify existing projects that may benefit from it.

Do not automatically replace previously approved selections without user confirmation.

---

# 12. Licensing and provenance

Track:
- Source.
- Author or organisation.
- Original URL.
- Licence name and version.
- Commercial-use permission.
- Modification permission.
- Redistribution permission.
- Attribution requirements.
- Verification status.
- Verification date.
- Supporting documentation.

Support:
- Original artwork.
- User uploaded.
- Open source.
- Commercially licensed.
- OEM reference.
- Unknown / unverified.

Do not assume publicly accessible artwork is free to reuse.

Distinguish between:
- Internal use.
- Production dashboard use.
- Redistribution in exported collections.

Unverified or restricted assets must be flagged.

---

# 13. Vehicle HMI taxonomy

Create an extensible taxonomy covering:

1. Engine and powertrain.
2. Electrical system.
3. Battery and charging.
4. Braking system.
5. Safety and restraints.
6. Lighting and visibility.
7. Fuel system.
8. Body and doors.
9. Wheels and tyres.
10. Transmission and gears.
11. Motorcycle-specific indicators.
12. Chassis and suspension.
13. Powersports indicators.
14. EV and hybrid indicators.
15. Driver and rider assistance.
16. Connectivity and communication.
17. Navigation and GPS.
18. Vehicle information.
19. Maintenance and service.
20. General warnings and status indicators.

Allow administrators to add categories, tags, and synonyms.

Do not hardcode the taxonomy.

---

# 14. Visual design system

Use a hybrid visual direction:
- OEM-informed conventions.
- Original artwork.
- Clear, recognisable shapes.
- Consistent proportions.
- Minimal unnecessary detail.
- Good small-display legibility.

Suggested defaults:
- SVG viewBox: 48 × 48.
- Stroke width: 2.5–3 units.
- Rounded caps and joins.
- Outline-first design.
- Transparent background.
- Semantic colours.

| Purpose | Colour | Hex |
|---|---|---|
| Critical warning | Red | #E53935 |
| Caution | Amber | #F5A623 |
| Active | Green | #22A06B |
| Information | Blue | #2585D8 |
| Neutral | White | #E9EEF5 |

These are design defaults, not regulatory specifications.

Provide light, dark, and transparent preview backgrounds.

---

# 15. OEM references and standards

Maintain a separate reference library for documenting symbol meaning and OEM conventions.

Use as reference only. Do not attempt to download or reproduce paywalled standards (ISO/SAE); record them as citations.

- ISO 2575.
- SAE J2402.
- Manufacturer manuals.
- Motorcycle manuals.
- Powersports operator guides.

Reference sources:

- https://www.iso.org/standard/68409.html
- https://saemobilus.sae.org/standards/j2402_202311-road-vehicles-symbols-controls-indicators-tell-tales
- https://github.com/tabler/tabler-icons
- https://creativecommons.org/publicdomain/zero/1.0/
- https://www.bmw-motorrad.com/
- https://www.yamaha-motor.eu/
- https://www.ktm.com/
- https://www.polaris.com/
- https://can-am.brp.com/
- https://operatorsguides.brp.com/

Do not reproduce protected OEM artwork without permission.

Do not claim ISO or SAE compliance without proper verification.

---

# 16. LVGL and embedded systems export

Support embedded dashboard development, especially LVGL and C/C++ workflows.

Reference:
https://lvgl.io/tools/imageconverter

Provide:
- SVG downloads.
- PNG conversion.
- Configurable output resolutions.
- LVGL conversion instructions.
- C/C++ declarations where appropriate.
- Asset manifests.
- Consistent filenames.
- Export documentation.

Document LVGL 8 and LVGL 9 differences.

For LVGL 9, examples may use:

```c
lv_obj_t * img = lv_image_create(parent);
lv_image_set_src(img, &icon_asset);
```

Use appropriate legacy APIs for LVGL 8.

Do not claim SVG files are automatically supported by every LVGL configuration.

Do not generate fake embedded asset declarations.

---

# 17. Django application architecture

Use a modular Django project.

Suggested structure:

```text
vehicle_hmi/
│
├── manage.py
├── config/
│   ├── settings/
│   ├── urls.py
│   ├── asgi.py
│   └── wsgi.py
│
├── apps/
│   ├── core/
│   ├── accounts/
│   ├── assets/
│   ├── taxonomy/
│   ├── projects/
│   ├── requirements/
│   ├── matching/
│   ├── compilations/
│   ├── reports/
│   ├── licensing/
│   └── references/
│
├── templates/
│   ├── base.html
│   ├── components/
│   ├── dashboard/
│   ├── assets/
│   ├── projects/
│   ├── requirements/
│   ├── matching/
│   ├── reports/
│   └── registration/
│
├── static/
│   ├── css/
│   ├── js/
│   └── images/
│
├── media/
│   ├── original_assets/
│   ├── thumbnails/
│   ├── derived_assets/
│   └── exports/
│
├── services/
│   ├── asset_import/
│   ├── metadata/
│   ├── matching/
│   ├── compilation/
│   └── reporting/
│
├── tests/
├── requirements/
├── .env.example
└── README.md
```

This is a proposed structure. Adjust it where there is a sound architectural reason.

Do not duplicate service logic across Django apps.

### Application responsibilities

- `assets`: uploads, metadata, variants, asset records.
- `taxonomy`: categories, tags, vehicle types.
- `projects`: project creation and management.
- `requirements`: project requirement imports and validation.
- `matching`: matching algorithms and confirmed mappings.
- `compilations`: project-specific asset packaging.
- `reports`: availability, missing, and exception reports.
- `licensing`: licences and provenance.
- `references`: OEM and standards references.
- `accounts`: authentication and permissions.
- `core`: shared functionality.

Use Django models, forms, views, services, template tags, and reusable templates appropriately.

---

# 18. Database design

Separate the following entities:

- Project.
- ProjectRequirement.
- IconConcept.
- Asset.
- AssetVariant.
- Category.
- VehicleType.
- AssetSource.
- Licence.
- AssetLicence.
- MatchingResult.
- ConfirmedMapping.
- Compilation.
- CompilationItem.
- ImportJob.
- ExportJob.
- OEMReference.
- ApprovalRecord.
- AuditLog.

Use relational relationships, indexes, validation, and appropriate unique constraints.

Avoid placing the entire application state into one model or one JSON field.

Use JSON fields only for genuinely variable metadata where relational columns are not appropriate.

---

# 19. Frontend implementation requirements

Build the interface using Django templates.

Use:
- A shared base template.
- Reusable navigation.
- Template inheritance.
- Reusable cards.
- Table partials.
- Modal partials.
- Form components.
- Consistent messages and notifications.

Use JavaScript for:
- Drag-and-drop uploads.
- Upload progress.
- Preview interactions.
- Small UI enhancements.
- Client-side validation where helpful.

Use HTMX where appropriate for:
- Filtering asset tables.
- Updating matching results.
- Reviewing candidates.
- Updating project status.
- Refreshing report sections.
- Loading paginated results.

Do not move business logic into browser JavaScript.

Do not create a separate frontend application.

Use Bootstrap 5 or Tailwind CSS, not both. Select the approach that best fits the existing workspace.

Ensure accessibility, responsive layouts, and clear error states.

---

# 20. Security and data integrity

Implement:
- File-content validation.
- File-size limits.
- SVG sanitisation.
- Secure ZIP extraction.
- Duplicate detection.
- Authentication.
- Role-based access.
- Upload permissions.
- Export permissions.
- Audit logging.
- Protection against path traversal.
- Safe storage paths.
- CSRF protection.
- Environment-based secrets.

Preserve original assets.

Never silently overwrite files or approved project selections.

---

# 21. Testing requirements

Use Django's testing framework or an appropriate Python testing framework such as pytest.

Test:

### Asset management
- Single upload.
- Bulk upload.
- Archive import.
- File validation.
- SVG sanitisation.
- Duplicate detection.
- Metadata extraction.

### Requirements
- CSV import.
- XLSX import.
- JSON import.
- TXT import.
- Column mapping.
- Duplicate detection.
- Invalid input handling.

### Matching
- Exact matches.
- Normalised matches.
- Synonym matching.
- Semantic candidates.
- Ambiguous matches.
- No matches.
- Vehicle-specific matching.
- User-confirmed mappings.

### Compilation
- Correct asset selection.
- Duplicate prevention.
- Package generation.
- Manifest generation.
- Licence reports.
- Missing reports.
- Recompilation.

### Security
- Restricted exports.
- Invalid uploads.
- Malicious SVGs.
- Permission enforcement.

Test important browser workflows as well.

---

# 22. Documentation

Create documentation covering:
- Installation.
- Python environment setup.
- Dependencies.
- Database configuration.
- Environment variables.
- Running Django.
- Application architecture.
- Database relationships.
- URL structure.
- Forms and upload workflows.
- Requirements templates.
- Matching logic.
- Confidence interpretation.
- Project compilation.
- Missing-icon reports.
- Licensing.
- LVGL exports.
- Backup and recovery.
- Deployment.

Include:
- `requirements.txt` or a suitable dependency management configuration.
- `.env.example`.
- Database migration instructions.
- Development setup instructions.

Never commit secrets.

---

# 23. Implementation phases

## Phase 1: Inspect workspace

Inspect:
- Existing Python code.
- Current framework.
- HTML templates.
- Static files.
- Database configuration.
- Dependencies.
- Existing assets.

Preserve reusable code.

Present the proposed architecture and implementation plan.

## Phase 2: Foundation

Implement:
- Django configuration or preserve the existing framework.
- Database.
- Authentication.
- Main layout.
- Navigation.
- Base templates.
- Initial models.

## Phase 3: Asset library

Implement:
- Uploads.
- Bulk imports.
- File validation.
- Metadata extraction.
- Previews.
- Categories.
- Search.
- Filtering.
- Provenance.
- Licensing.

## Phase 4: Project management

Implement:
- Project creation.
- Project details.
- Requirements templates.
- CSV/XLSX/JSON/TXT imports.
- Column mapping.
- Manual requirements.
- Validation.

## Phase 5: Matching engine

Implement:
- Exact matching.
- Normalisation.
- Synonyms.
- Semantic candidates.
- Confidence classification.
- Human review.
- Confirmed mappings.

## Phase 6: Compilation and reporting

Implement:
- Project-specific collections.
- Asset selection.
- ZIP generation.
- Manifests.
- Availability reports.
- Missing-icon reports.
- Ambiguous-match reports.
- Licence reports.

## Phase 7: Reconciliation

Implement:
- Incremental uploads.
- Rematching.
- Status updates.
- Historical results.
- Recompilation.
- Identification of newly available assets for existing projects.

## Phase 8: LVGL export

Implement:
- Image conversion workflows.
- LVGL export settings.
- C/C++ declarations.
- Documentation.

## Phase 9: Testing and refinement

Run tests, fix issues, improve usability, and complete documentation.

---

# 24. Acceptance criteria

The application is not complete until:

1. I can upload individual assets.
2. I can upload multiple assets.
3. I can import different supported formats.
4. The application validates and indexes assets.
5. I can browse and search the central library.
6. I can create multiple dashboard projects.
7. I can upload project-specific icon requirements.
8. I can map columns from different requirement formats.
9. The application matches requirements against the library.
10. It identifies exact, possible, ambiguous, and missing matches.
11. I can review and confirm uncertain matches.
12. I can compile selected assets into a project-specific package.
13. I can download the package.
14. I can generate availability reports.
15. I can generate missing-icon reports.
16. I can export reports as CSV, XLSX, and PDF.
17. I can upload missing assets later.
18. I can rerun matching without recreating the project.
19. The application updates project availability.
20. Historical selections and compilation results are preserved.
21. Licensing restrictions are respected.
22. LVGL-oriented export workflows are supported.
23. Core functionality has automated tests.
24. The system remains extensible.

---

# 25. Claude Code execution instructions

- Inspect the workspace before modifying it.
- Preserve existing Python code and HTML templates where possible.
- Do not introduce React or a separate frontend application.
- Do not assume the library contains any initial assets.
- Do not hardcode a fixed icon inventory.
- Do not hardcode categories.
- Do not rely exclusively on filenames for matching.
- Do not treat semantic similarity as functional equivalence.
- Do not silently select ambiguous matches.
- Do not classify unverified assets as production-ready.
- Do not invent licensing information.
- Do not overwrite original assets.
- Do not discard historical project results.
- Keep business logic in Python services.
- Use Django templates for presentation.
- Use HTMX or lightweight JavaScript for interactions where appropriate.
- Write meaningful tests.
- Document significant decisions.
- Prioritise working functionality over decorative mockups.

When a feature cannot be implemented immediately, document the limitation honestly.

Do not build unnecessary complexity before the core workflow works.

---

# 26. First task

The workspace starts empty apart from CLAUDE.md, this spec, editor settings and a setup script. Skip deep workspace inspection.

Present:
- Proposed architecture.
- Database schema (models and relationships).
- Project structure.
- Development phases.
- Dependencies.
- Technical risks.

Then STOP and wait for my approval before writing code.

After approval, implement one phase at a time. At the end of each phase:
1. Run the test suite and fix failures.
2. Summarise what was built, what was deferred, and any decisions made.
3. Stop and wait for me to review and commit before starting the next phase.

## Most important user experience

I should be able to:

1. Find and upload icon asset files.
2. Build a central library over time.
3. Create a dashboard project.
4. Upload a list of icons that the project requires.
5. Have the application find and compile the icons already available.
6. Receive an accurate report showing what is available, missing, ambiguous, or restricted.
7. Focus my external research exclusively on the missing icons.
8. Upload newly acquired icons and update the project without starting again.

**Build this as a reusable Python-based platform using server-rendered HTML templates, not as a standalone JavaScript frontend.**