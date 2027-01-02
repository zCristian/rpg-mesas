---
paths:
  - "contas/**"
  - "templates/account/**"
  - "templates/allauth/**"
  - "templates/socialaccount/**"
  - "mesas/templatetags/destino.py"
  - "templates/cotton/aceite.html"
---

# Accounts, login and the legal pages

- `contas` holds the custom user (`AUTH_USER_MODEL = 'contas.User'`, an `AbstractUser` plus `celular` (required only to create a mesa, digits with country code, `contas/celular.py`) and `celular_respondido` (answered the question, so it is asked once); `foto` is the Google avatar, `inicial` the fallback letter) and `/perfil/` (first and last name). `/privacidade/` is the privacy policy, and the Google consent screen links to it. It describes only the personal data the site stores today, so update its text and date when a milestone adds some (M4: check-in and presence). `/termos/` is the terms of use (18+, a mestre who charges says so in the description, which notices are sent): update it when a rule it cites changes; `test_a_trava_de_saida_e_a_do_site` ties the 30 min to `TRAVA_SAIDA`. `<c-aceite />` on login and signup states the age and the acceptance. `EMAIL_DE_CONTATO` and `NOME_DO_RESPONSAVEL` set the contact and the responsible person on both pages. Reference it as `settings.AUTH_USER_MODEL` in FKs or `get_user_model()`, never `auth.User`.
- **Login is django-allauth, passwordless**, under `/contas/` (`config/urls.py`). Google appears only when `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` are set (credentials in settings, never a `SocialApp` row). Login and signup by a 6-digit e-mail code are on when `LOGIN_POR_EMAIL` is true (default: `DEBUG`); otherwise `SOCIALACCOUNT_ONLY` (Google only), because Railway blocks SMTP and there is no domain for e-mail yet. allauth builds its URLs at import, so `contas/tests.py` checks the Google-only mode in a subprocess. `ModelBackend` stays in `AUTHENTICATION_BACKENDS` so the admin still logs in with username and password. `contas.contexto.login` gives every template `login_com_google`/`login_por_email`. Overridden screens and texts: `templates/account/` (login, signup, code entry, e-mails in `email/`, flash messages in `messages/`), `templates/allauth/` (layout and Bootstrap elements) and `templates/socialaccount/` (Google errors). Login redirects back via `?next=` and names the mesa it returns to (`mesa_de_destino`, in `mesas/templatetags/destino.py`); joining never happens automatically after login.
- The login greeting names the button waiting on the mesa: `contas/adaptador.py` (`ACCOUNT_ADAPTER`) keeps the destination, and `acao_na_mesa_de_destino` reads it.
