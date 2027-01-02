---
name: publicar
description: Publica o Vai Rolar. Roda os testes, sobe a versão do rodapé, faz o commit no formato do projeto, envia ao GitHub e confere no site. Use só quando o usuário pedir, na mensagem dele, para fazer commit, enviar ao GitHub, subir ou publicar ("pode fazer o commit e publicar como 1.16"). Nunca por conta própria.
argument-hint: "[versão, ex.: 1.16]"
---

# Publicar

Enviar para a `main` publica o site, que é a demo mostrada à loja. Faça só o que foi
pedido: "faz o commit" para no passo 4; "sem enviar" também. Outro ramo vai para o
GitHub sem mudar o site: pule a versão e o passo 6.

Versão pedida: $ARGUMENTS (vazio: escolha pelo passo 2).

## 1. Ver o que vai

    git fetch -q; git status -sb; git diff --stat; git log --oneline origin/main..

- Atrás do `origin`: pare e conte ao usuário.
- Commits antigos ainda não enviados vão junto: diga quais são.
- Adicione arquivo por arquivo, nunca `git add -A`. `teste.sqlite3`, `design/svg/` e
  `.claude/agent-memory/` ficam fora do Git de propósito.
- Mudou `models.py`: `manage.py makemigrations --check --dry-run`, e a migração vai no
  mesmo commit. O servidor a aplica ao iniciar.
- Variável nova em `.env.example`: ela precisa existir no Railway antes do envio, e
  quem a cria é o usuário. Avise antes de enviar.

## 2. Subir a versão

`VERSAO` em `config/versao.py`, no mesmo commit da novidade. Vale o número que o
usuário disser. Sem número: novidade sobe o segundo (1.15 → 1.16), correção sobe o
terceiro (1.15 → 1.15.1). Não sobe se nada muda no site (notas, `design/`, `.claude/`).
Termine o primeiro parágrafo do commit com "Versão 1.16."

## 3. Testar

    .venv/bin/python manage.py test --parallel 4

Uns 8 segundos. Falhou: repita sem `--parallel` para ver qual teste foi, mostre ao
usuário e não faça o commit.

## 4. Fazer o commit

Um por tarefa, com o formato do CLAUDE.md, lido de `git commit -q -F -`:

    feat(mesas): o que a pessoa passa a ver ou fazer

    Duas ou três linhas com o que mudou e o porquê. Versão 1.16.

    Plano: M7 — <tarefa da nota 09, ou "pedido do usuário (data), fora da lista da nota 09">

Sem `Co-Authored-By` e sem citar o Claude.

## 5. Enviar

    git push -q origin main

Um hook roda os testes de novo antes do envio. Se barrar, corrija a causa: não contorne.

## 6. Conferir no ar

    bash .claude/skills/publicar/no_ar.sh

Espera até 5 minutos o rodapé mostrar o commit novo. Rode com limite de tempo de 360
segundos ou em segundo plano. Depois abra o endereço da tela que mudou e confira a
mudança na página, só lendo: não entre com conta, não crie mesa e não abra link de
check-in, que grava ao ser aberto.

Não entrou no ar: não envie de novo por cima. O motivo está no Railway, na página do
serviço, em "Deployments", e quem abre é o usuário. Para voltar atrás, `git revert` e
novo envio, com o ok dele.

## 7. Contar

Marque a tarefa na nota 09 do cofre, se ela estiver lá. Ao usuário: a versão, o que
entrou no ar e o que você conferiu, em poucas linhas.
