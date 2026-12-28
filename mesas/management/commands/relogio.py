"""Os avisos que saem pela hora, e não por um toque: o lembrete e o check-in aberto (mesas/avisos.py).

O bin/iniciar.sh deixa este comando rodando ao lado do site. Ele olha o banco uma vez por
minuto, o que não deixa o servidor dormir: por isso só funciona com AVISOS_PELO_RELOGIO=True,
para um plano da hospedagem que fique sempre ligado (2026-12-27).
"""

import logging
import time

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import close_old_connections

from mesas import avisos

logger = logging.getLogger(__name__)
INTERVALO = 60  # segundos


class Command(BaseCommand):
    help = 'Manda o lembrete das mesas e o aviso de check-in aberto, uma vez por minuto.'

    def add_arguments(self, parser):
        parser.add_argument('--uma-vez', action='store_true', help='Olha uma vez só e termina (para testar).')

    def handle(self, *args, uma_vez=False, **options):
        if not (uma_vez or settings.AVISOS_PELO_RELOGIO):
            self.stdout.write('Avisos pelo relógio desligados (AVISOS_PELO_RELOGIO).')
            return
        while True:
            for avisar in (avisos.lembrar, avisos.chamar_para_o_checkin):
                try:
                    avisar()
                except Exception:
                    logger.exception('O relógio falhou em %s; tenta de novo daqui a pouco.', avisar.__name__)
            if uma_vez:
                return
            close_old_connections()
            time.sleep(INTERVALO)
