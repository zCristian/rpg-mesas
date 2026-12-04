# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

RPG Mesas: a web app that lets game stores organize in-person RPG and board game tables (mesas). It covers scheduling, sign-up, check-in and a store dashboard. Product documentation lives in an Obsidian vault at `~/Documents/projetos/cristian/RPG Mesas/` and is the source of truth for domain rules. The UI language, README and domain vocabulary are Brazilian Portuguese (`LANGUAGE_CODE = 'pt-br'`, `TIME_ZONE = 'America/Sao_Paulo'`), so keep user-facing strings and domain names in Portuguese (loja, mesa, inscrição).

## Product context (read before planning work)

Key notes in the vault (`~/Documents/projetos/cristian/RPG Mesas/`):
- `09 - Plano de execução.md`: **the implementation plan**. Milestones M0–M6, models and fields, business rules, routes, dependencies per milestone, and the "Depois da demo" list (things NOT to build now). Check off tasks there as they are completed.
- `08 - Demo para apresentação.md`: the demo story that defines the scope. If a task doesn't serve this story, it waits.
- `05 - Cuidados e decisões.md`: decisions log. Append new decisions with a date.
- `07 - Modelos de estabelecimento.md`: how stores charge (by hour/table, entry fee, consumption). This drives the cost-per-person rule.

Current status (2026-12-04): environment ready (M0 partly done); starting M1 (models + admin + deploy).

## Working with the user

The user knows Python but is **learning Django through this project**. Explain Django concepts as they come up, and let them write the meaningful business-logic pieces (vagas, lista de espera, check-in rules). Talk to the user in Brazilian Portuguese.

## Commands

All commands run inside the virtualenv at `.venv/`:

```bash
source .venv/bin/activate
python manage.py runserver                # dev server at http://127.0.0.1:8000 (admin at /admin)
python manage.py makemigrations mesas     # after changing mesas/models.py
python manage.py migrate
python manage.py test                     # all tests
python manage.py test mesas.tests.SomeTestCase.test_method   # a single test
```

New dependencies: `pip install <pkg>`, then `pip freeze > requirements.txt`. No linter or formatter is configured.

## Architecture

- A plain Django 6.1 project with SQLite (`db.sqlite3` is gitignored) and only the stock `django-admin startproject` setup so far.
- `config/` is the project package (settings, root `urls.py`, wsgi/asgi). `mesas/` is the single domain app (stores, tables, sign-ups). Its models, views, admin and tests are still empty, and `mesas` has no `urls.py` yet. When you add one, include it from `config/urls.py`.
- Templates load through `APP_DIRS=True` (`mesas/templates/`). `TEMPLATES['DIRS']` is empty, so a project-level templates folder has to be added to settings before it works.
- Email uses the console backend, configured through the `MAILERS` setting. `SECRET_KEY` is hardcoded and `DEBUG=True`; these are dev-only defaults, and a `.env` is gitignored for future secrets.
- Project-local skills in `.claude/skills/` (`django-templates`, `htmx-patterns`) point to the intended frontend approach: server-rendered Django templates with HTMX partials instead of a JS framework.
