---
paths:
  - "static/css/**"
  - "templates/_estilos.html"
  - "templates/base.html"
  - "templates/cotton/**"
  - "templates/icones/**"
  - "static/fontes/**"
  - "static/img/**"
  - "design/logo/**"
  - "design/icones.py"
  - "design/previa.html"
  - "mesas/tests/test_lugares.py"
---

# CSS, colors, pieces, icons and logo

- **CSS:**
  - Three layers, loaded in this order by `templates/_estilos.html`; on a tie, the later rule wins. `base/` holds `tokens.css` and `pagina.css`; `componentes/` has one file per component, named after its template, in alphabetical order; `paginas/` holds what only one page uses.
  - Every color is a `--rm-*` token named by its role (`--rm-contexto` is the gray of the charts' context columns), so never write a color outside `tokens.css`. The green of the old palette split in two roles: `--rm-principal` (violet: buttons, links, the dice, chart highlights) and `--rm-bom` (green: seats open, a rise, someone arrived); amber stays the waitlist, `--rm-queda` (soft red) is a number that fell, and `--rm-tabuleiro` (teal) is board games in charts. The `-rgb` triples for Bootstrap change together with their color.
  - **Thickness is one rule**, in `base/pecas.css`: a hard shadow under `.btn`, `.filtro`, `.escolha > label` and `.cartao-link`, plus the `:active` that sinks it (down in 0.09s, back in 0.24s; a sunk piece has a zeroed shadow, never `none`, so the color doesn't fade on the way). A component only sets `--peca-altura` and `--peca-lado`. The selected option (`.filtro.ativo`, a checked `.escolha`) stays sunk, with no side, so it is not mistaken for the screen's violet button. Keep it for what is tappable (and the seats): info boxes and dashboard cards stay flat. Fields are the opposite, recessed gray (`--rm-campo`) with a line below. Buttons: `btn-primary` (violet, one per screen), `btn-light` (white, the others), `btn-sair` (underlined text). A white piece inside a white card takes the page color (list in `botao.css`).
  - The font is Rubik, a variable woff2 in `static/fontes/` (OFL license beside it) declared in `pagina.css` and preloaded in `base.html`: no request to Google from visitors' phones.
  - Drawn icons are SVG files in `templates/icones/` (`rpg` d20, `tabuleiro` d6, `marca`, `checkin`), inlined by `<c-icone nome="rpg" />` in `currentColor`. Replacing a file replaces the icon everywhere.
  - The logo is in `design/logo/` (same files in the vault, `Materiais/logo/`): `vai-rolar-palavra.svg` (the word, letters as curves, used by `design/previa.html`), `vai-rolar-dado.svg` (the engraved die), `vai-rolar-dado-pequeno.svg` (flat, thin white lines between the faces) and `vai-rolar-aplicativo.svg` (source of the app's PNGs). `templates/icones/marca.svg` is the small die in `currentColor`, in the top bar. The favicon (`static/img/icone.svg`) has no lines, because at 16px they blur into the V. To change the logo, replace these files, run `design/icones.py` and re-render `static/img/previa.png` with the command in `design/previa.html`.
  - `<c-lugares :mesa :estado>` draws the seats as small hexagons on the cards, from the `lugares` filter (`templatetags/lugares.py`, tested in `test_lugares.py`): occupied, open, or closed when the store is full; none when the mesa no longer takes sign-ups or has more than 10 seats. `<c-assentos>` draws them large on the mesa page, with the name of who is in each. The large hexagon is `<c-assentos.peca>` (its width is `--peca`, and the letter follows), shared with the QR screen's `<c-chegadas>`. The "+" on an open seat submits the same form as the button (`form="form-entrar"`) or links to login; it is a shortcut for the finger, out of the tab order and hidden from screen readers. A refusal carries `autofocus`, which HTMX honors on swapped content, so the screen scrolls to it.
  - Touch and focus: `pagina.css` gives small links a 44px touch area with `::after` and draws one violet `:focus-visible` outline for everything (fields use their border). Buttons and fields are at least 44px tall. An empty state (`.vazio`) is plain text without a box, with real buttons when there is a next step. Alerts take their colors from `alerta.css`: amber is for the waitlist, red for refusals and a cancelled mesa.
  - The organizer's piece opens the mesa title (2026-12-24, option A on the canvas page "Quem organiza: alinhamento"): `<c-cabecalho>` with the `peca` slot. It is larger than the seats, sits on the page margin and has no name under it, so it never reads as one more seat; the text beside it says "Bruno A. organiza" ("Você organiza" to the organizer, so the actions below don't repeat it). It is where the frame and adornments will go. `--peca` is capped in `vw`, so enlarged text leaves the width to the title.
  - The mesa page's vertical space is counted: "Entrar na mesa" ends at 635px, visible without scrolling on a 390×664 or 360×640 screen. The demo banner is a thin strip under the top bar (`{% block faixa %}` in `base.html`). The top bar (2026-12-24, option F on the canvas page "Barra do topo"): on a phone, whoever is logged in sees only the die (`.barra-marca-curta`; the name stays for screen readers), Minhas mesas, Criar mesa and the profile; logged out or on a computer, the name shows too, and when it doesn't fit (enlarged text) it wraps to a clipped second line. "Criar mesa" there is `.barra-criar`, a pale violet piece, so the screen's violet button leads; the store page keeps its own "Criar mesa aqui" (the user's call), which already picks the store.
  - Line breaks: `h1` and `p` use `text-wrap: pretty`; short centered texts use `balance` (Firefox has no `pretty`). Not `balance` on titles: it breaks at the hyphen of "one-shot".
  - `legenda.css` must load before `mapa_de_calor.css`.
  - A new file goes into `_estilos.html` in the same commit, unless one page loads it in `{% block head %}`, as the catalog does.
