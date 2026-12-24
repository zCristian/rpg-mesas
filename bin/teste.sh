#!/bin/sh
# O site de teste, no seu computador, com os cosméticos ligados:
#
#     bin/teste.sh
#
# Usa um banco só dele (teste.sqlite3), que nasce como cópia do db.sqlite3: nada
# do que se faz aqui aparece no banco de sempre. Para recomeçar, apague o arquivo.
# Abre também no celular, no mesmo Wi-Fi, pelo endereço que aparece no fim.
# O código para entrar sai aqui no terminal.
set -e
cd "$(dirname "$0")/.."
. .venv/bin/activate

ip=$(hostname -I | cut -d' ' -f1)
export COSMETICOS=True DEBUG=True
export DATABASE_URL="sqlite:///$PWD/teste.sqlite3"
export ALLOWED_HOSTS="localhost,127.0.0.1,$ip"

if [ ! -f teste.sqlite3 ] && [ -f db.sqlite3 ]; then
  # A cópia do próprio SQLite sai inteira mesmo com o outro site aberto.
  python -c "import sqlite3; o = sqlite3.connect('file:db.sqlite3?mode=ro', uri=True); d = sqlite3.connect('teste.sqlite3'); o.backup(d)"
fi
python manage.py migrate --verbosity 0
python manage.py seed_demo --se-vazio
python manage.py vestir_demo

porta=${PORT:-8001}  # outra porta: o runserver de sempre pode ficar aberto
echo "No computador: http://127.0.0.1:$porta    No celular: http://$ip:$porta"
exec python manage.py runserver "0.0.0.0:$porta"
