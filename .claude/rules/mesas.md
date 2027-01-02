---
paths:
  - "mesas/services.py"
  - "mesas/models.py"
  - "mesas/views.py"
  - "mesas/forms.py"
  - "mesas/urls.py"
  - "mesas/compartilhar.py"
  - "config/palavras.py"
  - "mesas/templates/mesas/home.html"
  - "mesas/templates/mesas/loja.html"
  - "mesas/templates/mesas/mesa.html"
  - "mesas/templates/mesas/criar_mesa.html"
  - "mesas/templates/mesas/minhas_mesas.html"
  - "mesas/templates/mesas/meus_jogos.html"
  - "mesas/tests/test_agenda.py"
  - "mesas/tests/test_participacao.py"
  - "mesas/tests/test_preco.py"
  - "mesas/tests/test_custo.py"
  - "mesas/tests/test_criar_mesa.py"
  - "mesas/tests/test_minhas_mesas.py"
  - "mesas/tests/test_meus_jogos.py"
  - "mesas/tests/test_origem.py"
  - "mesas/tests/test_ocupacao.py"
  - "mesas/tests/test_palavras.py"
---

# Mesas: joining, price, creating, sharing

- **Business rules go in `mesas/services.py`:** plain functions for state-changing operations (entrar, sair/promover da espera, conflito de horário, check-in) that raise exceptions on rule violations. Views stay thin; side-effect-free calculations (custo por pessoa, vagas restantes) can be model methods. Time-dependent model methods (`Mesa.travada()`, `checkin_aberto()`, ...) take `agora=None` so tests can pin the clock. The window constants `JANELA_CHECKIN` and `TRAVA_SAIDA` live in `mesas/models.py`; services import them from there. Read-side rules for the pages live there too: `estado_da_mesa()` gives the situação and the *vagas disponíveis*, the smaller of the mesa's open seats and the store's free seats at that time (M3's entrar must use the same count), and `agenda_da_loja()` builds the 7-day agenda in 6 queries whatever the number of mesas (2 of them the store's hours), 7 when the person is logged in (`test_agenda.py` pins that with `assertNumQueries`). **The price per person is what the person looking pays right now** (2026-12-23): `Mesa.custo_por_pessoa(entrando)` splits the table among who is in it, organizer included; whoever is outside or on the waitlist (`entrando=True`) is counted in, up to a full table, and once nobody else can join everyone sees the split of who is in. So the same mesa shows different prices to different people, and each page gets the value ready-made (`custo` in the context, `ItemDaAgenda.custo`, `MinhaMesa.custo`): never call the method from a template. The WhatsApp text and the link preview carry the price for whoever receives them. Only criar mesa estimates a full table (`custo_dividido_por`), and says so. `test_preco.py` checks that the agenda, the mesa page and Minhas mesas agree. The home page ("O que você quer jogar?") shows one die per game type, linking to the store's agenda with `?tipo=`; `mesas_por_tipo()` counts in the agenda's own window, so the number matches what opens. The dice appear only while there is a single store: with a second one, where they lead is still to be decided, and the page falls back to the list (`lojas_com_a_proxima_mesa()`). `participacao_na_mesa()` says which button a person sees on the mesa page, with the same rules as entrar/sair (so the page never offers what will be refused), and `mesas_da_pessoa()` feeds `/minhas-mesas/`: próximas, canceladas (compact rows until the mesa's time passes; hidden at once from an organizer who cancelled their own mesa) and passadas. Refusal texts the page also shows (`ESPERA_FECHADA`, `SAIDA_FECHADA`, `CHECKIN_SO_COM_LUGAR`, ...) are constants there.
- **Who creates a mesa (2026-12-27):** a phone is required (`celular` in `MesaForm`, only for whoever has none; `services.criar_mesa` refuses and saves it only with the mesa). The live estimate is a GET, so the form has `hx-params="not celular"`: never let the number into a URL. The profile refuses to erase it while the person organizes a scheduled mesa. The store team gets "Falar com quem organiza" on the mesa page until it ends (`da_para_falar_com_quem_organiza`), a redirect to wa.me like "Avisar". Whoever has never organized a mesa that happened (ended, with a check-in) has up to 2 scheduled (`no_limite_de_quem_e_novo`), except the store's team. A deposit was weighed and turned down for now (note 05).
- **Where a person came from (2026-12-27, version 1.10):** `Inscricao.origem` is `agenda` (found on the site), `link` or empty (unknown); the last way in before joining counts. `views._origem` reads the Referer (same site → agenda; none or another site → link; the mesa itself, login or profile → unknown). Nothing goes in a cookie or session: it travels in the join form (`<c-botao origem>`) and in the login's `next` (`/m/12/?de=agenda`). The dashboard shows only totals ("Como acharam a mesa"), as the privacy policy says.
- **"Meus jogos" (2026-12-27, version 1.7):** `/meus-jogos/`, from Minhas mesas and the profile, only for the person: how many times they played each game (`services.jogos_da_pessoa`, 1 query). Counts ended mesas with their own check-in, or that they organized and that had one.
- **"Como chegar" (2026-12-28):** `<c-como-chegar :loja>` opens Google Maps with the store as the destination (`Loja.link_do_mapa`: name, address and city), on the store page and in the mesa page's "Onde" (beside the store's name, so it takes no height; hidden once the mesa is cancelled or over). It is only a link: no key, and Maps is the one that asks for the location.
- **"Adicionar na agenda" (2026-12-25):** `compartilhar.link_da_agenda` opens a filled-in event, for whoever has a seat, until check-in opens. The site has no access to anyone's calendar, so a cancelled mesa stays there; the event carries the link to check.
- A mesa title has up to 30 characters (`TITULO_MAXIMO` in `mesas/forms.py`, 2026-12-24): it is a name, not a description (the game and the level have their own fields), and it fits in 2 lines beside the organizer's piece on a phone. Only the criar-mesa form enforces it; the database field takes 100, so older mesas stay valid.
- `Mesa.titulo_com_jogo` ("Tormenta20: A torre do mago") is for every place where the game is not shown beside the title: WhatsApp, link preview, QR, check-in, login, the compact lists and the dashboard. It doesn't repeat a game the title already names, and the mesa needs its `jogo` in `select_related`.
- Improper words (2026-12-24): `sem_palavra_impropria` (`config/palavras.py`) is the validator on the mesa's title and description and on the person's name (profile and e-mail signup). It compares whole words after undoing accents, number-for-letter and repeated letters. Words left out on purpose are explained in the file; an example that should pass or be refused goes in `test_palavras.py`. A name that comes from Google and what is typed in the admin are not checked.
