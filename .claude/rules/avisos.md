---
paths:
  - "mesas/avisos.py"
  - "contas/avisos.py"
  - "contas/celular.py"
  - "mesas/views_da_loja.py"
  - "mesas/management/commands/relogio.py"
  - "mesas/templates/mesas/loja_avisar.html"
  - "contas/templates/contas/perfil.html"
  - "templates/cotton/avisos.html"
  - "static/js/avisos.js"
  - "static/js/perguntas.js"
  - "mesas/tests/test_avisos.py"
---

# Phone, "Avisar" and automatic notices

- **Phone and "Avisar" (2026-12-25):** the mesa page asks for the phone once, after the person has a place (`pedir_celular`); it is edited in the profile. When the team cancels, it lands on `/l/<slug>/avisar/`: everyone from the mesas the store cancelled, until the mesa's time passes. "Avisar" (`avisar_pessoa`) is a GET that records an `AvisoDeCancelamento` and redirects to wa.me with the text. The number is never written on a page, and `registrar_aviso` only serves people on that list: keep it so, because the privacy policy promises it. This WhatsApp path stays for whoever has not turned on the automatic notices (next item). Of the demo people, only the organizers have a phone (`CELULAR_DE_EXEMPLO`, the user's call on 2026-12-27, so the team's button shows on example mesas). Its area code, 00, does not exist, so it is nobody's: never give demo people a number that could be someone's.
- **Automatic notices, Web Push (2026-12-27, version 1.6):** `mesas/avisos.py` says who gets one and its text (a cancelled mesa: everyone in it and on the waitlist plus the organizer, except whoever cancelled; a promotion from the waitlist: that person), called by the services inside the transaction. `contas/avisos.py` sends after the commit, in a thread, to each `Aparelho` (a browser where the person turned them on). The VAPID key is derived from `SECRET_KEY`, so there is nothing to configure; if it changes, `static/js/avisos.js` registers again on the next visit. `registrar` only accepts the hosts in `SERVICOS`, because the server calls that address: keep the list closed. `sub` is the site's address, never an e-mail. `<c-avisos onde="mesa|perfil">` asks only after the person has a place, one question at a time (it hides the phone one); logging out forgets the device. An iPhone needs the site on the home screen. Two notices go out by the clock (version 1.8): the reminder 3h before (`avisos.lembrar`) and "Check-in aberto" to the store's team, one per start time (`avisos.chamar_para_o_checkin`). The `relogio` command, started by `bin/iniciar.sh` beside gunicorn, calls both every minute, and the mesa records what was sent. It is off unless `AVISOS_PELO_RELOGIO=True`, because it keeps the server from sleeping (the Free plan's credit); pages promise the reminder only when it is on. `requirements.txt` leaves out `playwright` and `greenlet`: drop them after a `pip freeze`.
