#!/usr/bin/env bash
# One-time WSL2 (Ubuntu) setup for the Vehicle HMI project.
# Run from the project folder:  bash setup_wsl.sh
set -euo pipefail

DB_NAME="${DB_NAME:-vehicle_hmi}"
DB_USER="${DB_USER:-vehicle_hmi}"
DB_PASS="${DB_PASS:-change-me-locally}"

if [[ "$PWD" == /mnt/* ]]; then
  echo "WARNING: this project is on the Windows drive ($PWD)."
  echo "Move it under ~/ (e.g. ~/projects/vehicle-hmi) for much better speed."
  read -rp "Continue anyway? [y/N] " ans; [[ "$ans" =~ ^[Yy]$ ]] || exit 1
fi

echo "==> System packages"
sudo apt update
sudo apt install -y \
  git curl build-essential unzip ripgrep \
  python3 python3-venv python3-dev python3-pip \
  postgresql postgresql-contrib libpq-dev \
  libmagic1 libcairo2 libpango-1.0-0 libpangoft2-1.0-0 libjpeg-dev zlib1g-dev
# libmagic1  -> python-magic (real file-type detection)
# libcairo2  -> cairosvg (SVG -> PNG for LVGL exports)
# libpango*  -> WeasyPrint (PDF reports)

echo "==> Starting PostgreSQL"
sudo service postgresql start

echo "==> Creating database and user (skips if they exist)"
sudo -u postgres psql -tc "SELECT 1 FROM pg_roles WHERE rolname='${DB_USER}'" | grep -q 1 \
  || sudo -u postgres psql -c "CREATE ROLE ${DB_USER} LOGIN PASSWORD '${DB_PASS}' CREATEDB;"
sudo -u postgres psql -tc "SELECT 1 FROM pg_database WHERE datname='${DB_NAME}'" | grep -q 1 \
  || sudo -u postgres psql -c "CREATE DATABASE ${DB_NAME} OWNER ${DB_USER};"

echo "==> Python virtual environment (.venv)"
python3 -m venv .venv
./.venv/bin/pip install --upgrade pip wheel

echo "==> Git"
[[ -d .git ]] || git init -b main
[[ -f .gitignore ]] || cat > .gitignore <<'EOF'
.venv/
__pycache__/
*.pyc
.env
media/
staticfiles/
.pytest_cache/
.coverage
htmlcov/
.claude/settings.local.json
EOF

[[ -f .env ]] || cat > .env <<EOF
DEBUG=True
SECRET_KEY=dev-only-$(python3 -c 'import secrets;print(secrets.token_urlsafe(40))')
DATABASE_URL=postgres://${DB_USER}:${DB_PASS}@localhost:5432/${DB_NAME}
ALLOWED_HOSTS=localhost,127.0.0.1
EOF

echo
echo "Done. Python: $(./.venv/bin/python --version)  |  Postgres: $(psql --version)"
echo "Note: after restarting WSL, run 'sudo service postgresql start' if Postgres is not running."





 sudo service postgresql start                                                                                                                                                                                  [ OK ] 
 python3 -m venv .venv
 .venv/bin/python manage.py runserver
