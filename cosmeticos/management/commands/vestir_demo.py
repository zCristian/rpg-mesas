"""Dá uma cor e um título a parte das pessoas da demo, para ver os cosméticos em uso no site de teste.

    python manage.py vestir_demo

Não muda quem já escolheu. Um terço fica sem escolher: também é preciso ver o padrão.
Não roda com a chave COSMETICOS desligada, como na produção.
"""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from cosmeticos.catalogo import CORES, TITULOS
from cosmeticos.models import Escolha
from mesas.management.commands.seed_demo import PESSOAS_DA_DEMO


class Command(BaseCommand):
    help = 'Dá uma cor e um título a parte das pessoas da demo (só com COSMETICOS ligado).'

    def handle(self, *args, **options):
        if not settings.COSMETICOS:
            raise CommandError('Os cosméticos estão desligados: falta COSMETICOS=True.')
        ids = dict(get_user_model().objects.filter(username__in=[username for username, *_ in PESSOAS_DA_DEMO])
                   .values_list('username', 'pk'))
        cores = [slug for slug in CORES if slug != 'roxo']
        com_cor = [username for n, (username, *_) in enumerate(PESSOAS_DA_DEMO) if n % 3 != 2 and username in ids]
        titulos = list(TITULOS)
        for n, username in enumerate(com_cor):
            cor, titulo = cores[n % len(cores)], titulos[n % len(titulos)]
            escolha, _ = Escolha.objects.get_or_create(usuario_id=ids[username], defaults={'cor': cor, 'titulo': titulo})
            # A versão antes dos títulos deu só a cor: completa quem continua como ela deixou.
            if escolha.cor == cor and not escolha.titulo:
                Escolha.objects.filter(pk=escolha.pk).update(titulo=titulo)
        self.stdout.write(f'{len(com_cor)} pessoas da demo com cor e título.')
