#!/usr/bin/env bash
# Espera o site publicado mostrar, no rodapé, o commit enviado.
#
#     bash .claude/skills/publicar/no_ar.sh [commit] [segundos]
#
# Sem nada, espera o último commit desta pasta por até 5 minutos. Sai com 1 se não entrar.
set -u
site=https://rpg-mesas-production.up.railway.app/
pasta=$(dirname "$0")
commit=$(git -C "$pasta" rev-parse "${1:-HEAD}") || exit 2
commit=${commit:0:7}
limite=${2:-300}

while :; do
  pagina=$(curl -sL -m 30 "$site")
  if grep -qF "($commit)" <<<"$pagina"; then
    echo "No ar: $(grep -oE 'Versão [0-9.]+' <<<"$pagina" | head -1), commit $commit, após ${SECONDS}s."
    exit 0
  fi
  if ((SECONDS >= limite)); then
    echo "Não entrou no ar em ${limite}s. Esperado: $commit. No site: $(grep -oE '\([0-9a-f]{7}\)' <<<"$pagina" | head -1)"
    exit 1
  fi
  sleep 8
done
