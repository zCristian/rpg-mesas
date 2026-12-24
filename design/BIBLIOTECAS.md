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

A skill `generate-icons` (`.claude/skills/`) vem de
[sergiobanhos/generate-icons](https://github.com/sergiobanhos/generate-icons),
commit `e407e6d28d8a6f4c4a81f31da6c7bc18380e7712`, licença MIT, sem as pastas
`docs/` e `examples/`. O agente usa só o guia de desenho e o validador.

## Ferramentas de SVG

Ficam em `design/svg/` (`npm install --ignore-scripts` lá dentro) e não vão para o site.

| Ferramenta | Versão | Licença | Para quê |
|---|---|---|---|
| [Paper.js](https://github.com/paperjs/paper.js) (`paper-jsdom`) | 0.17.0 | MIT | Juntar, recortar e cruzar formas: `design/svg/formas.mjs` |
| [SVGO](https://github.com/svg/svgo) | 4.1.0 | MIT | Limpar o SVG pronto: `design/svg/svgo.config.mjs` |
