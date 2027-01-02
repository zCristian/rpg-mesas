---
paths:
  - "config/settings.py"
  - "config/versao.py"
  - "config/urls.py"
  - "config/wsgi.py"
  - "bin/**"
  - "railpack.json"
  - "requirements.txt"
  - ".python-version"
  - ".env.example"
  - "contas/management/commands/garantir_admin.py"
  - "mesas/tests/test_versao.py"
---

# Settings, static files and deploy

- **Settings (`config/settings.py`)** is a single file driven by environment variables. `python-dotenv` loads `.env` locally (real env vars win over the file), and `dj-database-url` reads `DATABASE_URL` (SQLite `db.sqlite3` when unset, PostgreSQL in production). `DEBUG` defaults to `False`. When `DEBUG=False`, HTTPS-behind-proxy settings turn on (`SECURE_PROXY_SSL_HEADER`, SSL redirect, secure cookies). `RAILWAY_PUBLIC_DOMAIN` (set by Railway) is appended to `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS`. `.env.example` documents every variable; add new ones there.
- **Static files:** whitenoise serves them in production from `STATIC_ROOT=staticfiles/` (filled by `collectstatic`). The `staticfiles` storage and `WHITENOISE_AUTOREFRESH` are chosen from `DEBUG` *at import time*, so dev and local tests use the plain storage. `whitenoise.runserver_nostatic` makes whitenoise serve them under `runserver` too, with `max-age=0`: without it the browser kept the old CSS with the new page (2026-12-28). A run with `DEBUG=False` (production, CI without `.env`) uses the compressed manifest storage, which needs `collectstatic` first.
- **Version in the footer (`config/versao.py`, 2026-12-24):** `VERSAO` is raised by hand in the commit that takes something to `main` (1.1 for a feature, 1.0.1 for a fix). Beside it goes the published commit (`RAILWAY_GIT_COMMIT_SHA`), hidden on phones; outside Railway the footer says "teste", so the test site is never mistaken for production.
- **Email** uses the console backend via Django 6.1's `MAILERS` setting. Because of it, `check --deploy` reports `mail.E001`, which is expected until a real provider (and a domain) exists; then set `LOGIN_POR_EMAIL=True` in production. `SECURE_HSTS_SECONDS` (W004) is left off until there is a custom domain.
- **Deploy (Railway):** Railpack builds from `requirements.txt` and `.python-version`; `railpack.json` sets the start command to `bin/iniciar.sh`, which runs `collectstatic`, `migrate`, `garantir_admin` (`contas`: creates the superuser from `DJANGO_SUPERUSER_*` if missing, refuses weak passwords) and `seed_demo --se-vazio`, then `exec gunicorn`. Everything in it must stay idempotent: it runs on every start, including each wake-up on the Free plan. No Railway pre-deploy command or healthcheck is used (pre-deploy runs in a separate container, so `collectstatic` output would not persist). Production variables are listed in the README.
