# Bibliotecas de ícones

Para consulta do agente `designer`. Ficam em `design/bibliotecas/`, fora do Git
e do site publicado; só o ícone escolhido vai para `templates/icones/`.

| Biblioteca | Pasta | Versão (commit) | Licença |
|---|---|---|---|
| [Tabler Icons](https://github.com/tabler/tabler-icons) | `tabler/` (a pasta `icons/` do repositório) | `8274fc637765c4219ff3c33bbba3a316d6fd7a3c` | MIT |
| [game-icons](https://github.com/game-icons/icons) | `game-icons/` | `82d948812bfe3f269ef8f731dcdb07b08160edc4` | CC BY 3.0, com crédito ao autor (alguns são CC0: ver `license.txt`) |

Para baixar de novo, clone cada repositório no commit da tabela e copie a pasta
indicada, com o arquivo de licença.

A skill `web-design-guidelines` (`.claude/skills/`) vem de
[vercel-labs/agent-skills](https://github.com/vercel-labs/agent-skills), commit
`18e8440f8e9eebe072fe1617bf19af957e942a97`, licença MIT.
O `impeccable` é um plugin do Claude Code, instalado só neste projeto e neste
computador: `claude plugin marketplace add pbakaus/impeccable --scope local` e
`claude plugin install impeccable@impeccable --scope local`. A telemetria dele
está desligada em `.impeccable/config.json`.
