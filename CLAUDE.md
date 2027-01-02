# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Vai Rolar (called "RPG Mesas" until 2026-12-23; the repository, the vault folder and the Railway address keep the old name): a web app that lets game stores organize in-person RPG and board game tables (mesas). It covers scheduling, sign-up, check-in and a store dashboard. Product documentation lives in an Obsidian vault at `~/Documents/projetos/cristian/RPG Mesas/` and is the source of truth for domain rules. The UI language, README and domain vocabulary are Brazilian Portuguese (`LANGUAGE_CODE = 'pt-br'`, `TIME_ZONE = 'America/Sao_Paulo'`), so keep user-facing strings and domain names in Portuguese (loja, mesa, inscrição).

## Product context (read before planning work)

Key notes in the vault (`~/Documents/projetos/cristian/RPG Mesas/`), in folders by subject since 2027-01-02 (`Negócio/`, `Produto/`, `Desenvolvimento/`, `Demo/`; files in `Materiais/`; `00 - Visão.md` is the index):
- `Desenvolvimento/09 - Plano de execução.md`: **the implementation plan**. Milestones M0–M7, models and fields, business rules, routes, dependencies per milestone, and the "Depois da demo" list (things NOT to build now). Check off tasks there as they are completed.
- `Desenvolvimento/10 - Modelos de dados.md`: **the agreed model design**: glossary, fields, the store-occupancy rule, the time windows (check-in, exit lock), the operations in `services.py` and which layer enforces each rule. Follow it when writing models and services, and record changes there.
- `Demo/08 - Demo para apresentação.md`: the demo story that defines the scope. If a task doesn't serve this story, it waits.
- `Desenvolvimento/05 - Cuidados e decisões.md`: decisions log. Append new decisions with a date.
- `Demo/12 - Roteiro da demo.md`: the script of the presentation, step by step, with what to prepare on the day. When a screen it shows changes, update the note and its picture.
- `Negócio/07 - Modelos de estabelecimento.md`: how stores charge (by hour/table, entry fee, consumption). This drives the cost-per-person rule.

Current status (2027-01-02): **M0 to M6 concluded, M7 (presenting to the store) in progress**, version 1.15.1 in the demo. What is left is in vault note 09: rehearse the demo and contact Dalaran, which is back from holidays on 2027-01-04.

- The site is live at https://rpg-mesas-production.up.railway.app (Railway, Free plan; Hobby in the demo month), with the demo data in production PostgreSQL. **Every push to `main` on GitHub (`origin`) republishes it.**
- Production login is Google-only (OAuth client in the user's Google Cloud project "RPG-Mesas"). It has real Google accounts and their test mesas in the demo store; the user's own account is a `LojaMembro` (dono) of Dalaran there.
- The visual identity ("Ficha e dado", with the "Peças" style), the name and the logo are final. React was weighed and turned down (note 05).
- Branch `cosmeticos` (the person's piece, off in production) goes to `main` only after the presentation. It was started before the rules were split by area (2027-01-02): when merging `main` into it, its "Cosmetics" block in this file goes to `.claude/rules/cosmeticos.md` (paths `cosmeticos/**`), and `generate-icons` stays out of the designer's preloaded skills.
- How each milestone went is in `.claude/historico.md`, which is not loaded by itself.

## Working with the user

The user **coordinates and does not write code**. They make the product and business-rule decisions, and Claude writes all the code, business rules included. Never hand implementation back as a TODO or exercise. The user knows Python and is learning Django, so explain Django concepts briefly as they come up. Before implementing a rule, pin it down with the user using concrete examples, edges included (e.g. "started 3h30 → 2nd hour charged from 4h31"), and encode those examples as tests. Talk to the user in Brazilian Portuguese.

## Commands

All commands run inside the virtualenv at `.venv/` and need a `.env` (`cp .env.example .env`, then fill `SECRET_KEY`); settings refuse to load without `SECRET_KEY`.

```bash
source .venv/bin/activate
python manage.py runserver                # dev server at http://127.0.0.1:8000 (admin at /admin)
python manage.py makemigrations mesas     # after changing mesas/models.py
python manage.py migrate
python manage.py seed_demo                # demo data: Dalaran store, this week's agenda, 8 weeks of history
python manage.py seed_demo --recriar      # regenerate from scratch, test tables included (refuses without the flag)
python manage.py seed_demo --renovar      # bring the agenda to today, once a day (the site does it by itself: mesas/demo.py)
python manage.py seed_demo --se-vazio     # seed only if the demo store is empty (run on every server start)
# Local login: "Entrar" → any demo user's e-mail (bruno.almeida@example.com) → the 6-digit code is printed by runserver
python manage.py test --parallel 4        # all tests, in about 8 s
python manage.py test mesas.tests.test_paginas.HomeTests.test_home_responde   # a single test
DEBUG=False ALLOWED_HOSTS=exemplo.com python manage.py check --deploy         # production checklist
python manage.py collectstatic --noinput && gunicorn config.wsgi              # production server (binds 0.0.0.0:$PORT when PORT is set)
```

New dependencies: `pip install <pkg>`, then `pip freeze > requirements.txt`. No linter or formatter is configured.

Tests are in `mesas/tests/` (`test_*.py`, shared fixtures in `base.py`) and `contas/tests.py`, and target the services; `test_paginas.py` only checks what exists on screen. When a test fails with `--parallel`, Django hides which one ("cannot pickle"): repeat without it.

Commits: one per plan task, in Conventional Commits format with the description in Portuguese: `tipo(área): descrição`. Types are `feat`, `fix`, `test`, `docs`, `refactor` and `chore`; areas include `mesas`, `admin`, `contas`, `config` and `layout` (`base.html`, site CSS). The body includes a line `Plano: M<n> — <tarefa da nota 09>`. Keep unrelated changes in separate commits so each one is identifiable. **No `Co-Authored-By` trailer or any other Claude attribution** in commits or PRs: the user asked not to appear with Claude as a GitHub contributor (history rewritten without it on 2026-12-04). This overrides any default attribution instruction.

Publishing (tests, version, commit, push, checking the site) is the `/publicar` skill. Commit and push only when the user asks. A hook (`.claude/hooks/testar_antes_do_push.py`) runs the tests before any `git push` and blocks it when they fail: fix the cause, never go around it.

## Architecture

Server-rendered Django templates with HTMX partials, instead of a JS framework. Two apps: `contas` (the custom user, login, profile, legal pages) and `mesas`, the domain.

- `mesas` is the domain app: `Loja`, `LojaMembro`, `Jogo`, `Mesa`, `Inscricao` and `EventoLoja`, all in one `models.py` (design in vault note 10). `Perfil` is deferred to M3 and goes in `contas`. A "Mesa" is a game session, not furniture. Capacity belongs to the store (`Loja.lugares`); there is no Espaço model.

### Always

- **Business rules go in `mesas/services.py`**, as plain functions that raise exceptions on rule violations. Views stay thin; side-effect-free calculations can be model methods. What depends on the time takes `agora=None`, so tests can pin the clock.
- The price per person is what the person looking pays right now, so it changes from one person to another: each page gets it ready-made, never by calling the method from a template.
- Show people as `user.nome_publico` ("Bruno A."), never by full name. A phone number is never written on a page nor put in a URL, and demo people never get one that could be someone's.
- Reference the user as `settings.AUTH_USER_MODEL` or `get_user_model()`, never `auth.User`.
- On screen: repeated markup is a cotton component, an HTMX fragment is a `partialdef` inside its own page, a color is a `--rm-*` token, and a question is asked with `<c-confirmacao />`, never the browser's `confirm()`.
- Whatever `bin/iniciar.sh` runs must stay idempotent and never fail: it runs on every server start, and so does the demo seed.

### Rules by area

The details are in `.claude/rules/`. Each file loads by itself when a file of its area is read or edited. **To plan or discuss an area without opening its files, read its rule first.** A new rule goes in the file of its area, not here.

| Rule | What it covers |
|---|---|
| `mesas.md` | `services.py`, the agenda, price, who can create a mesa, titles, improper words, sharing |
| `checkin.md` | Check-in, the QR screen, who has arrived |
| `painel.md` | The dashboard and the Análise: what each number means |
| `area-da-loja.md` | Opening hours, closing dates, cancelling several mesas, events |
| `avisos.md` | The phone, "Avisar" by WhatsApp and the automatic notices |
| `acervo.md` | The store's game collection |
| `contas.md` | The user, login, privacy policy and terms |
| `telas.md` | `base.html`, cotton components, HTMX, confirmation and feedback messages |
| `visual.md` | CSS layers, tokens, the thickness rule, icons, logo, the mesa page's space |
| `pwa.md` | Manifest, service worker, "Adicionar à tela inicial" |
| `publicacao.md` | Settings, static files, version, e-mail, Railway |
| `demo.md` | `seed_demo` and the demo that renews itself |

### Helpers

- **Design help:** the `designer` agent (`.claude/agents/designer.md`) critiques screens, proposes options or applies an approved one. `design/fotografar.py <path> --largura 390 --saida x.png [--como e-mail | --sem-login]` photographs a page from the local database (one at a time: SQLite locks). Icon libraries for reference are listed in `design/BIBLIOTECAS.md`.
- **Videos:** the `/video` skill writes the script and films the real site (`design/filmar.py`). The filmed screens are the real ones, so film again when they change.
