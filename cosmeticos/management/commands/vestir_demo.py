"""Dá uma cor a parte das pessoas da demo, para ver os cosméticos em uso no site de teste.

    python manage.py vestir_demo

Não muda quem já escolheu. Um terço fica sem escolher: também é preciso ver o padrão.
Não roda com a chave COSMETICOS desligada, como na produção.
"""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from cosmeticos.catalogo import CORES
from cosmeticos.models import Escolha
from mesas.management.commands.seed_demo import PESSOAS_DA_DEMO


class Command(BaseCommand):
    help = 'Dá uma cor a parte das pessoas da demo (só com COSMETICOS ligado).'

    def handle(self, *args, **options):
        if not settings.COSMETICOS:
            raise CommandError('Os cosméticos estão desligados: falta COSMETICOS=True.')
        ids = dict(get_user_model().objects.filter(username__in=[username for username, *_ in PESSOAS_DA_DEMO])
                   .values_list('username', 'pk'))
        cores = [slug for slug in CORES if slug != 'roxo']
        com_cor = [username for n, (username, *_) in enumerate(PESSOAS_DA_DEMO) if n % 3 != 2 and username in ids]
        Escolha.objects.bulk_create(
            [Escolha(usuario_id=ids[username], cor=cores[n % len(cores)]) for n, username in enumerate(com_cor)],
            ignore_conflicts=True,
        )
        self.stdout.write(f'{len(com_cor)} pessoas da demo com cor.')
