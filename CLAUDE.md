# Vehicle HMI Icon Library

Django platform for managing vehicle dashboard icon assets, matching them against
project requirements, and compiling project packages. Full spec: @docs/SPEC.md
(read the relevant section before starting each phase; don't reload all of it every time).

## Environment
- WSL2 Ubuntu, project lives under ~/ (not /mnt/c).
- Python virtualenv: `.venv` — always use `.venv/bin/python`, never system pip.
- PostgreSQL local; connection in `.env` (DATABASE_URL). Never commit `.env`.
- If the DB is unreachable: `sudo service postgresql start`.

## Commands
- Run server: `.venv/bin/python manage.py runserver`
- Migrations: `.venv/bin/python manage.py makemigrations && .venv/bin/python manage.py migrate`
- Tests: `.venv/bin/pytest`
- Lint/format: `.venv/bin/ruff check . && .venv/bin/ruff format .`

## Rules
- Server-rendered Django templates + HTMX + Bootstrap 5 (local static). No React/Node build.
- Business logic in `services/`; views stay thin.
- Matching uses normalisation, synonyms and fuzzy matching only — no external AI APIs.
- Never overwrite original assets or approved selections; never invent licence data.
- Work one phase at a time. At the end of a phase: run tests, summarise, then stop for review.
- Add dependencies to `requirements/` files, pinned, and say why.
