---
name: video
description: Escreve o roteiro e gera um vídeo curto, vertical e com legendas, do Vai Rolar em uso (procurar mesa, entrar, criar mesa, check-in, painel). Use quando o usuário pedir um vídeo do site, refazer um vídeo ou mudar os textos de um.
argument-hint: "[o que mostrar]"
---

# Vídeo do Vai Rolar

Pedido: $ARGUMENTS

Não mexa no código do site para fazer o vídeo.

## O vídeo

- Vertical, 1080x1920, sem som: vai por WhatsApp e é visto no celular.
- De 15 a 30 segundos. Uma história só, contada por uma pessoa usando o site.
- Abertura com uma pergunta ou problema de quem assiste, já escrita no primeiro
  quadro (é a miniatura no WhatsApp); de 3 a 5 cenas; o logo no fim.
- Uma legenda por cena, com até 2 linhas de 24 letras, no imperativo ou dizendo
  o ganho. Uma parte pode sair em roxo, *entre asteriscos*. A legenda diz o que a
  tela não diz sozinha, e nunca promete o que o site não faz.
- Cada legenda fica pelo menos 2 segundos, e a tela com o resultado, 3.
- As telas são as do site de verdade, com a faixa "Demonstração": não a esconda,
  porque a loja é real e as mesas são inventadas. O painel e a tela do QR não têm
  a faixa: nesses, use "aviso" no roteiro ("Mesas e números de exemplo"). Nada de
  conta de gente real.

## Como fazer

1. Leia no cofre (`~/Documents/projetos/cristian/RPG Mesas/Demo/`) as notas 08 e 12:
   a história da demo e o que já se fala na apresentação.
2. Escreva `design/video/<nome>.json`, no formato de `entrar-na-mesa.json`. As ações e
   as opções (`agora`, `da_loja`, `chega`, `aviso`) estão no começo de
   `design/filmar.py`. Ache os seletores nos templates.
3. Mostre o roteiro em tabela (cena, o que se vê, legenda, segundos). Só filme
   sem aprovação se o pedido já disser para fazer o vídeo.
4. Rode `.venv/bin/python design/filmar.py design/video/<nome>.json`. Se mudou só
   texto, use `--so-montar`, que aproveita a última filmagem.
5. Tire quadros com o ffmpeg (o primeiro, o meio de cada cena, cada toque e o
   último) e olhe com Read: legenda inteira, dedo no botão certo, tela certa.
   Não entregue um vídeo que você não viu.

O programa refaz a demo numa cópia do banco local, filma o site quadro a quadro
(Playwright no Chrome instalado) e monta o MP4 com o HyperFrames. O resultado sai em
`design/video/saida/`, fora do Git. Precisa de `pip install playwright` (fora do
`requirements.txt`: o servidor não usa), Node e ffmpeg no PATH, e `npm install` em
`design/video/`.

## Mudar o modelo

`design/video/modelo.html` tem a Rubik e as cores de `static/css/base/tokens.css`.
Mudar o estilo é decisão do usuário. O HyperFrames transforma o HTML em vídeo quadro a
quadro, e por isso cobra algumas regras:

- O que aparece e some tem `class="clip"`, `data-start` e `data-duration`, em segundos.
  A duração do vídeo é a do `#root`: o que passar dela é cortado.
- Uma linha do tempo só, parada (`gsap.timeline({ paused: true })`), registrada em
  `window.__timelines['main']` depois dos movimentos.
- Nada que dependa do relógio, do acaso ou da internet: `Date.now()`, `Math.random()`,
  timers, `repeat: -1`. Fontes e imagens ficam em `assets/`.
- Não anime `display` nem `visibility` de um `.clip`: anime um filho. Num elemento que o
  GSAP move, não use `transform` no CSS.
- O `<video>` fica `muted`, sem `play()` nem `pause()`.

`design/filmar.py` já roda a conferência (`lint`) antes de montar. Para mais detalhes,
procure "hyperframes" no context7. Use o programa de
`design/video/node_modules/.bin/hyperframes`, com `HYPERFRAMES_NO_TELEMETRY=1`, e não
rode `events`, `feedback`, `auth`, `share`, `publish` nem `cloud`: mandam dados para
fora. Não acrescente música nem narração sem pedido.

## Entregar

O roteiro em tabela, a duração, o caminho absoluto do MP4 e o que ficou sem conferir.
Commit e envio, só se o usuário pedir.
