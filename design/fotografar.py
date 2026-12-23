"""
Fotografa uma página do site em PNG, na largura de um celular ou computador.

    .venv/bin/python design/fotografar.py /componentes/ --largura 390 --saida /tmp/catalogo.png

Usa o banco local e o Google Chrome, sem precisar do runserver. A página é
vista por uma pessoa da equipe do site criada só para a foto (ou por ninguém,
com --sem-login, ou por alguém da demo, com --como e-mail): tudo o que for gravado é desfeito no fim.
"""
import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings'


def html_da_pagina(caminho, sem_login, como):
    import django
    django.setup()
    from django.contrib.auth import get_user_model
    from django.db import transaction
    from django.test import Client

    with transaction.atomic():
        cliente = Client(HTTP_HOST='localhost')
        if como:
            cliente.force_login(get_user_model().objects.get(email=como))
        elif not sem_login:
            cliente.force_login(get_user_model().objects.create(
                username='fotografia', first_name='Foto', is_staff=True, is_superuser=True,
            ))
        resposta = cliente.get(caminho, follow=True)
        transaction.set_rollback(True)
    if resposta.status_code != 200:
        sys.exit(f'{caminho} respondeu {resposta.status_code}')
    # Os arquivos estáticos vêm direto da pasta: o Chrome não faz pedidos ao site.
    return resposta.content.decode().replace('"/static/', f'"{(RAIZ / "static").as_uri()}/')


def main():
    opcoes = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    opcoes.add_argument('caminho', help='por exemplo /l/dalaran/')
    opcoes.add_argument('--largura', type=int, default=390)
    opcoes.add_argument('--altura', type=int, default=1600)
    opcoes.add_argument('--saida', type=Path, required=True)
    opcoes.add_argument('--sem-login', action='store_true')
    opcoes.add_argument('--como', metavar='E-MAIL', help='vê a página como essa pessoa')
    args = opcoes.parse_args()

    html = html_da_pagina(args.caminho, args.sem_login, args.como)
    saida = args.saida.resolve()
    saida.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory() as pasta:
        pasta = Path(pasta)
        (pasta / 'pagina.html').write_text(html)
        # O Chrome tem uma largura mínima de janela; dentro de um iframe a
        # página recebe a largura exata, e as media queries também.
        (pasta / 'moldura.html').write_text(
            '<!DOCTYPE html><style>body{margin:0}iframe{border:0;display:block}</style>'
            f'<iframe src="pagina.html" width="{args.largura}" height="{args.altura}"></iframe>'
        )
        subprocess.run([
            'google-chrome', '--headless=new', '--hide-scrollbars',
            '--allow-file-access-from-files', '--virtual-time-budget=4000',
            f'--user-data-dir={pasta / "perfil"}',
            f'--window-size={max(args.largura, 500)},{args.altura}',
            f'--screenshot={saida}', (pasta / 'moldura.html').as_uri(),
        ], check=True, capture_output=True, timeout=90)
    if not saida.exists():
        sys.exit('O Chrome não gerou a foto.')
    print(saida)


if __name__ == '__main__':
    main()
