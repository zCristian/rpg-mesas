---
paths:
  - "mesas/services.py"
  - "mesas/horarios.py"
  - "mesas/views_da_loja.py"
  - "mesas/forms_da_loja.py"
  - "mesas/admin.py"
  - "mesas/templates/mesas/loja_*.html"
  - "static/css/paginas/area_da_loja.css"
  - "static/js/horarios.js"
  - "static/js/marcar.js"
  - "templates/cotton/mesa_marcavel.html"
  - "mesas/tests/test_area_da_loja.py"
  - "mesas/tests/test_eventos.py"
---

# Store area: hours, dates, cancelling, events

- **Store events (version 1.10):** `/l/<slug>/eventos/`, for the team. A weekly event is one `EventoLoja` per week sharing `serie`, so the agenda, capacity and dashboard need nothing special. `services.marcar_evento` skips the weeks the store is closed and marks none if one does not fit; `tirar_evento` never removes what already ended. The day page takes it off a single day.
- **Team's way in (2026-12-25):** the home page opens with "Minha loja" (or "Minhas lojas") for whoever has a `LojaMembro`, linking straight to the dashboard; the rest of the page is the same as any player's. The dashboard links to Dias e mesas (`/dias/`) and Ajustes.
- **Store area (2026-12-25, in the demo since version 1.1; vault note 16):**
  - The dashboard is the only entrance; `dias` and `ajustes` go back to it, and each deeper screen goes back to where the person came from (`?dia=` on `fechar`, `?de=ajustes` on a day). A new screen with two ways in needs the same.
  - `/l/<slug>/dias/` (one card per day), `/dias/<date>/` (mark and cancel several), `/fechar/`, `/ajustes/` and `/ajustes/semana/` (owner only: `Loja.e_dono`). Views in `mesas/views_da_loja.py` (the `da_equipe` decorator finds the store and checks the team), forms in `forms_da_loja.py`.
  - `mesas/horarios.py` is the only place that knows when the store opens. `Expediente.da_loja(loja, de, ate)` reads `HorarioDaSemana` and `DataDiferente` in 2 queries; each `DataDiferente` changes the day in the order it was created, so the last one wins. A store with no week registered has no limit; with one, a missing weekday is closed. Closing at or before the opening time means the next day.
  - `services.criar_mesa` refuses what does not fit whole (`loja_fechada`). The form offers only open days and hours (`static/js/horarios.js`, from the `#abertas` JSON), and the live estimate says the rest.
  - `mudar_data` saves the date and cancels the marked mesas in one transaction. `vistas` are the mesas the screen showed: if another one appeared, it refuses. `cancelar_mesas` cancels all first and only then promotes waitlists; if one cannot be cancelled, none is. `remover_data` and `mudar_semana` never cancel: they return the mesas left outside the hours, and the message lists them.
  - The team may cancel after the start while nobody checked in (`_da_para_cancelar`); the organizer only until the start. `Mesa.motivo_do_cancelamento` is shown on the mesa page and in Minhas mesas.
  - `static/js/marcar.js` counts the marked mesas and writes the confirmation question on the form (`hx-confirm`, `data-pergunta`, `data-detalhe`); with none marked it removes it, and closing does not ask. Inside such a form, an element with its own `hx-get` needs `hx-confirm="unset"`.
  - In the admin, dates are read-only (changing one may cancel mesas). The demo seed registers the week (also on server start, if missing), and a renewal does not bring example mesas back on a day the team closed.
