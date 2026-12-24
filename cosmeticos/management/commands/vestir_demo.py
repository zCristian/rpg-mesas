"""Dá uma cor ou um temático, e uma borda, a parte das pessoas da demo, para ver os cosméticos em uso no site de teste.

    python manage.py vestir_demo

Não muda quem já escolheu. Um terço fica sem escolher: também é preciso ver o padrão.
Não roda com a chave COSMETICOS desligada, como na produção.
"""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from cosmeticos.catalogo import CORES, MOLDURAS, PADROES, TEMAS
from cosmeticos.models import Escolha
from mesas.management.commands.seed_demo import PESSOAS_DA_DEMO


class Command(BaseCommand):
    help = 'Dá uma cor e uma borda a parte das pessoas da demo (só com COSMETICOS ligado).'

    def handle(self, *args, **options):
        if not settings.COSMETICOS:
            raise CommandError('Os cosméticos estão desligados: falta COSMETICOS=True.')
        ids = dict(get_user_model().objects.filter(username__in=[username for username, *_ in PESSOAS_DA_DEMO])
                   .values_list('username', 'pk'))
        cores = [slug for slug in CORES if slug != 'roxo']
        com_cor = [username for n, (username, *_) in enumerate(PESSOAS_DA_DEMO) if n % 3 != 2 and username in ids]
        molduras = ['', *MOLDURAS]
        # Um temático, um simples e um liso, em rodízio.
        temas, simples = list(TEMAS), list(PADROES)
        padroes = [(temas[n * 5 % len(temas)], simples[n % len(simples)], '')[n % 3] for n in range(len(com_cor))]
        for n, username in enumerate(com_cor):
            cor, moldura = cores[n % len(cores)], molduras[n % len(molduras)]
            escolha, _ = Escolha.objects.get_or_create(usuario_id=ids[username], defaults={
                'cor': cor, 'padrao': padroes[n], 'moldura': moldura})
            # A versão antes dos padrões deu só a cor e a borda: completa quem continua como ela deixou.
            if (escolha.cor, escolha.padrao, escolha.moldura) == (cor, '', moldura):
                Escolha.objects.filter(pk=escolha.pk).update(padrao=padroes[n])
        self.stdout.write(f'{len(com_cor)} pessoas da demo com a peça escolhida.')
