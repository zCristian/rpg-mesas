from django.conf import settings
from django.db import models

from .catalogo import opcoes_de_adereco, opcoes_de_cor, opcoes_de_moldura, opcoes_de_titulo


class Escolha(models.Model):
    """O que a pessoa escolheu para a peça dela. Quem nunca escolheu não tem linha aqui.

    Tabela própria, e não campos no User: com a chave COSMETICOS desligada, ou
    numa versão anterior do site, ninguém lê esta tabela, e nada quebra.
    """

    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, primary_key=True,
        related_name='escolha', verbose_name='pessoa',
    )
    cor = models.CharField('cor', max_length=30, blank=True, choices=opcoes_de_cor)
    titulo = models.CharField('título', max_length=30, blank=True, choices=opcoes_de_titulo)
    # Vazio é "do título". A etapa que libera cada uma está em etapas.py: guardar não basta para aparecer.
    moldura = models.CharField('moldura', max_length=30, blank=True, choices=opcoes_de_moldura)
    adereco = models.CharField('adereço', max_length=30, blank=True, choices=opcoes_de_adereco)
    # A última etapa da borda que a pessoa já viu anunciada (o aviso "Sua borda evoluiu").
    etapa_avisada = models.PositiveSmallIntegerField('etapa avisada', default=0)

    class Meta:
        verbose_name = 'escolha'
        verbose_name_plural = 'escolhas'

    def __str__(self):
        return str(self.usuario)
