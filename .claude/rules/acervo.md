---
paths:
  - "mesas/acervo.py"
  - "mesas/views_do_acervo.py"
  - "mesas/forms_do_acervo.py"
  - "mesas/management/commands/importar_acervo.py"
  - "mesas/templates/mesas/acervo*.html"
  - "mesas/templates/mesas/jogo.html"
  - "mesas/templates/mesas/jogos.html"
  - "static/css/paginas/acervo.css"
  - "static/js/de_quem.js"
  - "templates/cotton/capa.html"
  - "mesas/tests/test_acervo.py"
---

# The store's game collection

- **The store's game collection, "acervo" (2026-12-25, in the demo since version 1.4):**
  - `mesas/acervo.py` holds the rules, `views_do_acervo.py` and `forms_do_acervo.py` the screens. For players: `/l/<slug>/jogos/` and `/jogos/j/<jogo>/`; 404 while the store has no collection. For the team: `/l/<slug>/acervo/`, with `adicionar`, `colar` (shows what it understood, saves on the second tap) and one page per game.
  - `JogoDaLoja` has the copies and the facts (people, minutes, difficulty), per store. A game without the fact being asked is left out of that filter. "Fácil" is Leve and Médio-leve.
  - In a store with a collection, criar mesa asks "De quem é o jogo?" and the game is typed, with suggestions (our own list in `static/js/de_quem.js`, opened on tap, since the browser's `<datalist>` hardly shows on phones; the `<datalist>` stays as the source of the names and the fallback without JavaScript); without one it is the old catalogue select. `Mesa.leva_o_jogo` means no copy of the store is used. A name the site doesn't know becomes a `Jogo` with `sugerido=True`, saved by `services.criar_mesa` in the same transaction, and is not suggested to anyone until a store adds it.
  - All copies in use at the same time (`aviso_de_copias`) only warns, never blocks (the user's rule).
  - `importar_acervo <loja> <arquivo.json>` loads a list. `dados/` is out of Git: Dalaran's public list was read once, only the facts, for use on the user's computer; the demo has 15 example games (`ACERVO` in the seed, varied so each filter has something to show) until the store agrees.
  - Description and tags (2026-12-28) belong to the `Jogo`, the same for every store: one sentence of ours, up to 100 characters (never the publisher's text), and up to 2 of 5 fixed tags (`Jogo.Tag`, called "Estilo" on screen). A store only fills what is blank (`acervo.completar`; the fields leave its form once filled); changes go through the admin. The 15 example games get theirs from `TEXTOS` in the seed, which also fills blanks on every server start. The list shows only the tags some game on the shelf has.
  - One page for the games (2026-12-28, option B on the canvas page "Jogos numa página só"; `/jogos/todos/` redirects): search, the tags in a row that slides on a phone, and the whole list, visible as it opens. The three questions are a `<dialog>` behind "O que jogar?", and their answers become violet pieces with × on a row of their own, so they never push the tags away. Every filter is a link carrying the others in the address (`_endereco`), so it works without JavaScript. HTMX swaps `mesas/jogos.html#jogos`, everything but the search field (it keeps the cursor; the other filters reach it as hidden fields with `form="form-busca"`), and `#contagem` is the "Ver 11 jogos" button. With nothing found, each button removes one filter and says how many games come back.
  - `<c-capa :jogo>` is the place of the cover, a square with the die, until there are photos: the plan is a photo of the box taken by the store (not BGG, whose free licence is non-commercial).
  - "Mais jogados": mesas that happened (ended, with a check-in, as on the dashboard) in the last 4 weeks (`vezes_jogado`). The top 3 of what is on screen open the list (`acervo.procurar`), and the rest is alphabetical. The seed's `DOMINGOS` gives each past Sunday its game, so the ranking has variety.
