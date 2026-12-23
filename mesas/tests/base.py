"""Ajudantes comuns aos testes de ocupação, vagas e agenda.

Não começa com test_, então o Django não procura testes aqui.
"""

from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase

from mesas.models import EventoLoja, Inscricao, Jogo, Loja, Mesa

FUSO = ZoneInfo('America/Sao_Paulo')
ANTES = datetime(2026, 12, 1, 12, 0, tzinfo=FUSO)  # "agora" dos testes: antes de tudo


def assert_pedaco(teste: SimpleTestCase, resposta, inicio):
    """A resposta é só o pedaço que o HTMX troca: começa pelo elemento dele, sem a página em volta.

    Um {% partialdef %} renderizado sozinho não avisa o cliente de testes (o
    assertTemplateUsed não o vê), então o teste olha o HTML.
    """
    teste.assertEqual(resposta.status_code, 200)
    teste.assertTrue(resposta.content.decode().lstrip().startswith(inicio), resposta.content.decode()[:200])
    teste.assertTemplateNotUsed(resposta, 'base.html')


def as_(hora, minuto=0):
    """Quinta-feira, 10/12/2026, no horário dado."""
    return datetime(2026, 12, 10, hora, minuto, tzinfo=FUSO)


class LojaTestCase(TestCase):
    """Loja com 12 lugares, 12 jogadores, um mestre e os jogos Tormenta20 (RPG) e Catan (tabuleiro)."""

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.jogadores = [User.objects.create(username=f'jogador{i}') for i in range(12)]
        cls.mestre = User.objects.create(username='mestre')
        cls.loja = Loja.objects.create(
            nome='Dalaran', slug='dalaran', endereco='Rua', cidade='Joinville',
            lugares=12, modelo_cobranca=Loja.ModeloCobranca.HORA_MESA,
            preco_hora=Decimal('20.00'),
        )
        cls.jogo = Jogo.objects.create(nome='Tormenta20', slug='tormenta20', tipo=Jogo.Tipo.RPG)
        cls.catan = Jogo.objects.create(nome='Catan', slug='catan', tipo=Jogo.Tipo.TABULEIRO)

    def criar_mesa(self, inicio, fim, confirmados=0, espera=0, loja=None, vagas=10, jogo=None, organizador=None, **extra):
        """Mesa com `confirmados` jogadores confirmados (ocupa 1 + confirmados)."""
        mesa = Mesa.objects.create(
            loja=loja or self.loja, jogo=jogo or self.jogo, organizador=organizador or self.mestre,
            titulo=extra.pop('titulo', 'Mesa'), inicio=inicio, fim=fim, vagas=vagas, **extra,
        )
        pessoas = iter(self.jogadores)
        for _ in range(confirmados):
            Inscricao.objects.create(mesa=mesa, usuario=next(pessoas), status=Inscricao.Status.CONFIRMADO)
        for _ in range(espera):
            Inscricao.objects.create(mesa=mesa, usuario=next(pessoas), status=Inscricao.Status.ESPERA)
        return mesa

    def criar_evento(self, inicio, fim, lugares, titulo='Torneio'):
        return EventoLoja.objects.create(loja=self.loja, titulo=titulo, inicio=inicio, fim=fim, lugares=lugares)
