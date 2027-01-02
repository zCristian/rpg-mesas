---
paths:
  - "mesas/services.py"
  - "mesas/models.py"
  - "mesas/views.py"
  - "mesas/qr.py"
  - "mesas/templates/mesas/qr.html"
  - "mesas/templates/mesas/checkin.html"
  - "mesas/templates/mesas/mesa.html"
  - "templates/cotton/chegadas.html"
  - "static/css/paginas/qr.css"
  - "static/css/paginas/checkin.css"
  - "static/css/componentes/chegadas.css"
  - "mesas/tests/test_checkin.py"
---

# Check-in and the QR screen

- `fazer_checkin()` needs a confirmed inscription, the mesa's token, and a time between `checkin_abre_em` (start − 30 min since 2026-12-27, the same moment leaving locks; it was 1h30) and the end. Re-reading the QR returns the existing check-in. After a check-in, `sair_da_mesa` refuses.
- The check-in URL (`/m/<id>/checkin/<token>/`) is a GET that writes, on purpose. It is idempotent and needs the logged-in person, and `@login_required` sends logged-out people to login and back.
- `Mesa.e_cuidada_por()` (organizer or store team) guards cancelling, which is open until the start, and for the team also after it while nobody checked in (`cancelar_mesa`). The QR screen `/m/<id>/qr/` is for the store team only (2026-12-23), so presence is confirmed at the store: organizers and players never see the token, and the mesa page tells them the team shows the code. The dashboard has "Mostrar QR" on each mesa of today; printing is optional. When the team cancels someone else's mesa, `Mesa.cancelada_pela_loja` is set, so the mesa page and Minhas mesas say it was the store (the site sends no notifications); which member did it is not stored. `Loja.e_da_equipe()` (LojaMembro or superuser) guards `/l/<slug>/painel/` and the QR screen.
- The QR is an inline SVG from `mesas/qr.py` (`qrcode`, no Pillow).
- The QR screen (`qr.css`) shows the code and the people without scrolling: the people come below the code on a phone (up to 5) and beside it on a computer (up to 10), and on a short screen the code shrinks. `.so-impresso` texts (the store, who can check in) come out only on paper, where the page is just the card.
- "Quem já chegou" is on the QR screen and, without the code, on the mesa page while check-in is open (`Participacao.ve_chegadas`; 2026-12-23), for the organizer, the confirmed players and the store team (`Mesa.acompanhada_por`), never for people outside or on the waitlist. Both use the `presenca` partial of `qr.html`. It polls `qr/presenca/` every 5 s with `hx-swap="outerHTML"`, and the check-in deadline goes in the same partial. It drops its `hx-trigger` once the mesa ends, answers 286 (htmx's stop-polling code) without access, and reloads the page the person is on (`HX-Refresh`) when the mesa was cancelled with the screen open.
- `<c-chegadas :inscricoes>` draws each person as a seat piece, low and gray until the check-in, when it rises in violet with the time (above 10 people, name pills). Only who has just arrived moves: thanks to the `id` on each `<li>`, HTMX inserts it with the old class and sets the new one 20 ms later, so the CSS transition runs. Keep it a transition, since a keyframe animation would replay on every swap, and use no `container-type` there: with it, Chrome sometimes animates every piece when the page opens.
