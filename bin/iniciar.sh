#!/bin/sh
# Início do servidor em produção. No Railway, é chamado pelo railpack.json.
#
# Roda a cada início do container (deploy, reinício e, no plano grátis, cada
# vez que o serviço acorda). Tudo aqui é idempotente: rodar de novo não muda
# o que já está certo.
set -e

python manage.py collectstatic --noinput   # estáticos com hash para o whitenoise (~0,2 s)
python manage.py migrate --noinput         # aplica as migrações pendentes
python manage.py garantir_admin            # cria o admin pelas variáveis DJANGO_SUPERUSER_*, se faltar
python manage.py seed_demo --se-vazio      # dados da demo, só se a loja demo estiver vazia

# Ao lado do site: o lembrete e o "check-in aberto". Sem AVISOS_PELO_RELOGIO=True, termina na hora.
python manage.py relogio &

# exec: o gunicorn assume este processo e recebe direto o sinal de parada.
# Escuta em 0.0.0.0:$PORT (a hospedagem define PORT).
exec gunicorn config.wsgi --workers 2 --access-logfile -
