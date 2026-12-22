# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

RPG Mesas: a web app that lets game stores organize in-person RPG and board game tables (mesas). It covers scheduling, sign-up, check-in and a store dashboard. Product documentation lives in an Obsidian vault at `~/Documents/projetos/cristian/RPG Mesas/` and is the source of truth for domain rules. The UI language, README and domain vocabulary are Brazilian Portuguese (`LANGUAGE_CODE = 'pt-br'`, `TIME_ZONE = 'America/Sao_Paulo'`), so keep user-facing strings and domain names in Portuguese (loja, mesa, inscrição).

## Product context (read before planning work)

Key notes in the vault (`~/Documents/projetos/cristian/RPG Mesas/`):
- `09 - Plano de execução.md`: **the implementation plan**. Milestones M0–M6, models and fields, business rules, routes, dependencies per milestone, and the "Depois da demo" list (things NOT to build now). Check off tasks there as they are completed.
- `10 - Modelos de dados.md`: **the agreed model design**: glossary, fields, the store-occupancy rule, the time windows (check-in, exit lock), the operations in `services.py` and which layer enforces each rule. Follow it when writing models and services, and record changes there.
- `08 - Demo para apresentação.md`: the demo story that defines the scope. If a task doesn't serve this story, it waits.
- `05 - Cuidados e decisões.md`: decisions log. Append new decisions with a date.
- `07 - Modelos de estabelecimento.md`: how stores charge (by hour/table, entry fee, consumption). This drives the cost-per-person rule.

Current status (2026-12-22): **M2 built and deployed**; its done-criterion (a mesa link pasted in WhatsApp shows a good preview) waits for the user to check it on a phone. The public pages (store agenda `/l/<slug>/`, mesa page `/m/<id>/`, WhatsApp share, Open Graph preview) are live on Railway at https://rpg-mesas-production.up.railway.app (Free plan; Hobby in the demo month) with the demo data in production PostgreSQL; every push to `main` on GitHub (`origin`) redeploys. Next: M3, accounts and joining a mesa (see note 09). The "Entrar na mesa" button is rendered disabled until then.

`seed_demo` (`mesas/management/commands/seed_demo.py`) encodes the demo story from vault note 08. The `PROGRAMACAO` list there is the schedule: the Tormenta table on Thursday 19h with 2 open seats and R$16/person, a full table with a waitlist, and past weeks with check-ins and no-shows. It must respect every rule: capacity, one seat per person, check-in window. `test_seed_demo.py` checks those rules against the database. Demo users have unusable passwords, so the command is safe to run in production. It marks its store `demonstracao=True`, which shows a "Demonstração" banner and `noindex` on its pages (the store is real, the agenda is invented). Dates are relative to the day it runs, so the production agenda goes stale: refresh it with the admin action "Atualizar as datas da demo para esta semana" on the Loja list (the same as `--recriar`; it refuses any other store).

## Working with the user

The user **coordinates and does not write code**. They make the product and business-rule decisions, and Claude writes all the code, business rules included. Never hand implementation back as a TODO or exercise. The user knows Python and is learning Django, so explain Django concepts briefly as they come up. Before implementing a rule, pin it down with the user using concrete examples, edges included (e.g. "started 3h30 → 2nd hour charged from 4h31"), and encode those examples as tests. Talk to the user in Brazilian Portuguese.

## Commands

All commands run inside the virtualenv at `.venv/` and need a `.env` (`cp .env.example .env`, then fill `SECRET_KEY`); settings refuse to load without `SECRET_KEY`.

```bash
source .venv/bin/activate
python manage.py runserver                # dev server at http://127.0.0.1:8000 (admin at /admin)
python manage.py makemigrations mesas     # after changing mesas/models.py
python manage.py migrate
python manage.py seed_demo                # demo data: Dalaran store, this week's agenda, 2 weeks of history
python manage.py seed_demo --recriar      # regenerate (dates are relative to today; refuses without the flag)
python manage.py seed_demo --se-vazio     # seed only if the demo store is empty (run on every server start)
python manage.py test                     # all tests
python manage.py test mesas.tests.test_paginas.HomeTests.test_home_responde   # a single test
DEBUG=False ALLOWED_HOSTS=exemplo.com python manage.py check --deploy         # production checklist
python manage.py collectstatic --noinput && gunicorn config.wsgi              # production server (binds 0.0.0.0:$PORT when PORT is set)
```

New dependencies: `pip install <pkg>`, then `pip freeze > requirements.txt`. No linter or formatter is configured.

Commits: one per plan task, in Conventional Commits format with the description in Portuguese: `tipo(área): descrição`. Types are `feat`, `fix`, `test`, `docs`, `refactor` and `chore`; areas include `mesas`, `admin`, `contas`, `config` and `layout` (`base.html`, site CSS). The body includes a line `Plano: M<n> — <tarefa da nota 09>`. Keep unrelated changes in separate commits so each one is identifiable. **No `Co-Authored-By` trailer or any other Claude attribution** in commits or PRs: the user asked not to appear with Claude as a GitHub contributor (history rewritten without it on 2026-12-04). This overrides any default attribution instruction.

## Architecture

- **Settings (`config/settings.py`)** is a single file driven by environment variables. `python-dotenv` loads `.env` locally (real env vars win over the file), and `dj-database-url` reads `DATABASE_URL` (SQLite `db.sqlite3` when unset, PostgreSQL in production). `DEBUG` defaults to `False`. When `DEBUG=False`, HTTPS-behind-proxy settings turn on (`SECURE_PROXY_SSL_HEADER`, SSL redirect, secure cookies). `RAILWAY_PUBLIC_DOMAIN` (set by Railway) is appended to `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS`. `.env.example` documents every variable; add new ones there.
- **Static files:** whitenoise serves them in production from `STATIC_ROOT=staticfiles/` (filled by `collectstatic`). The `staticfiles` storage and `WHITENOISE_AUTOREFRESH` are chosen from `DEBUG` *at import time*, so dev and local tests use the plain storage. A run with `DEBUG=False` (production, CI without `.env`) uses the compressed manifest storage, which needs `collectstatic` first.
- **Apps:**
  - `contas` holds the custom user (`AUTH_USER_MODEL = 'contas.User'`, an `AbstractUser` with no extra fields yet). Reference it as `settings.AUTH_USER_MODEL` in FKs or `get_user_model()`, never `auth.User`.
  - `mesas` is the domain app: `Loja`, `LojaMembro`, `Jogo`, `Mesa`, `Inscricao` and `EventoLoja`, all in one `models.py` (design in vault note 10). `Perfil` is deferred to M3 and goes in `contas`. A "Mesa" is a game session, not furniture. Capacity belongs to the store (`Loja.lugares`); there is no Espaço model.
- **Business rules go in `mesas/services.py`:** plain functions for state-changing operations (entrar, sair/promover da espera, conflito de horário, check-in) that raise exceptions on rule violations. Views stay thin; side-effect-free calculations (custo por pessoa, vagas restantes) can be model methods. Time-dependent model methods (`Mesa.travada()`, `checkin_aberto()`, ...) take `agora=None` so tests can pin the clock. The window constants `JANELA_CHECKIN` and `TRAVA_SAIDA` live in `mesas/models.py`; services import them from there. Read-side rules for the pages live there too: `estado_da_mesa()` gives the situação and the *vagas disponíveis*, the smaller of the mesa's open seats and the store's free seats at that time (M3's entrar must use the same count), and `agenda_da_loja()` builds the 7-day agenda in 4 queries whatever the number of mesas (`test_agenda.py` pins that with `assertNumQueries`). Tests live in the `mesas/tests/` package (`test_*.py`, shared fixtures in `base.py`) and target the services; `test_paginas.py` only checks what exists on screen.
- **Templates:** project-level `templates/` holds `base.html` (and, from M3, allauth overrides). `base.html` loads Bootstrap 5.3.8 (CSS only; add the JS bundle only when a screen needs it) and htmx 2.0.11 from jsDelivr with SRI `integrity` hashes (change version and hash together), puts the CSRF token in `hx-headers` on `<body>`, renders Django messages (`MESSAGE_TAGS` maps error → `danger`), and exposes the blocks `title`, `head` and `content`. Description and Open Graph tags come from an optional `previa` dict in the context (`titulo`, `descricao`, `url`) that views build with `mesas/compartilhar.py` (also the WhatsApp texts); `og:image` must be an absolute URL (`{% static_absoluto %}`), and `static/img/previa.png` is rendered from `design/previa.html`. Site-wide CSS is `static/css/site.css` (project `static/`, via `STATICFILES_DIRS`); its `--rm-*` variables are provisional colors until the M5 visual identity. App pages go in `mesas/templates/mesas/` and extend `base.html`. URLs are namespaced (`app_name = 'mesas'`, so use `{% url 'mesas:home' %}`). `mesas/urls.py` is included at the root of `config/urls.py`. Brazilian formatting (19h30, 3h30, R$ 13,33, "Quinta, 24/12") lives in `mesas/formatos.py` and is exposed as template filters by `{% load formatos %}`: use those rather than Django's date/number filters. Show people as `user.nome_publico` ("Bruno A."), never by full name. A view that answers HTMX with a partial checks `pedido_parcial(request)` (it returns the full page for history restores) and sets `patch_vary_headers(response, ['HX-Request'])`. In production, a `{% static %}` pointing at a missing file is a 500 (manifest storage), so add the file in the same commit.
- **Email** uses the console backend via Django 6.1's `MAILERS` setting. Because of it, `check --deploy` reports `mail.E001`, which is expected until a real provider is chosen (M3, magic-link login). `SECURE_HSTS_SECONDS` (W004) is left off until there is a custom domain.
- **Deploy (Railway):** Railpack builds from `requirements.txt` and `.python-version`; `railpack.json` sets the start command to `bin/iniciar.sh`, which runs `collectstatic`, `migrate`, `garantir_admin` (`contas`: creates the superuser from `DJANGO_SUPERUSER_*` if missing, refuses weak passwords) and `seed_demo --se-vazio`, then `exec gunicorn`. Everything in it must stay idempotent: it runs on every start, including each wake-up on the Free plan. No Railway pre-deploy command or healthcheck is used (pre-deploy runs in a separate container, so `collectstatic` output would not persist). Production variables are listed in the README.
- Project-local skills in `.claude/skills/` (`django-templates`, `htmx-patterns`) point to the intended frontend approach: server-rendered Django templates with HTMX partials instead of a JS framework.
