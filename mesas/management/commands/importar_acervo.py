"""Põe no acervo de uma loja os jogos de um arquivo JSON, com a ficha de cada um.

    python manage.py importar_acervo dalaran dados/acervo.json

Cada jogo: {"nome", "de", "ate", "minutos", "dificuldade", "copias"}; só o nome é
obrigatório. O que já está no acervo é atualizado, e nada é apagado.
"""

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from mesas.acervo import NOME_MAXIMO, chave, por_no_acervo
from mesas.models import JogoDaLoja, Loja


class Command(BaseCommand):
    help = 'Importa o acervo de jogos de uma loja, de um arquivo JSON.'

    def add_arguments(self, parser):
        parser.add_argument('loja', help='O slug da loja, como no endereço.')
        parser.add_argument('arquivo', type=Path)

    @transaction.atomic
    def handle(self, *, loja, arquivo, **options):
        loja_do_acervo = Loja.objects.filter(slug=loja).first()
        if not loja_do_acervo:
            raise CommandError(f'Não há loja com o endereço {loja}.')
        try:
            jogos = json.loads(arquivo.read_text(encoding='utf-8'))
        except (OSError, ValueError) as erro:
            raise CommandError(f'Não consegui ler {arquivo}: {erro}') from erro
        niveis = {chave(rotulo): valor for valor, rotulo in JogoDaLoja.Dificuldade.choices}
        for jogo in jogos:
            por_no_acervo(
                loja_do_acervo, jogo['nome'][:NOME_MAXIMO], jogo.get('copias'), pessoas_de=jogo.get('de'), pessoas_ate=jogo.get('ate'),
                minutos=jogo.get('minutos'), dificuldade=niveis.get(chave(jogo.get('dificuldade') or ''), ''),
            )
        self.stdout.write(f'{len(jogos)} jogos lidos. {loja_do_acervo} tem {loja_do_acervo.acervo.count()} no acervo.')
