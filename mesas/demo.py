"""A loja de demonstração sempre em dia: a agenda dela se renova sozinha.

As mesas de exemplo têm datas relativas ao dia em que são geradas (seed_demo). Paradas,
acabam em uma semana, e quem abrisse o link da proposta encontraria a agenda vazia.

Por isso, as páginas que mostram a agenda chamam `manter_em_dia()`: a primeira visita de
cada dia gera tudo de novo, e as outras só conferem a data. É um GET que grava, como o do
check-in, e pelo mesmo motivo pode: repetir não muda nada. Um agendador no servidor não
serviria, porque no plano grátis do Railway o site dorme entre uma visita e outra.
"""

import logging
from io import StringIO

from django.core.management import call_command
from django.utils import timezone

from .management.commands.seed_demo import LOJA
from .models import Loja

logger = logging.getLogger(__name__)


def manter_em_dia():
    """Renova a agenda da loja de demonstração, se for de outro dia. Chame antes de buscar as mesas."""
    antiga = Loja.objects.filter(slug=LOJA['slug'], demonstracao=True).exclude(demo_renovada_em=timezone.localdate())
    if not antiga.exists():
        return
    try:
        call_command('seed_demo', '--renovar', stdout=StringIO())
    except Exception:
        # A página abre com a agenda que havia: um erro aqui esconderia o site de quem veio conhecer.
        logger.exception('A agenda da demonstração não se renovou.')
