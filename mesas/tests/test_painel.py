"""Testes dos números do painel da loja (services.painel_da_loja, M4).

"Agora" é quinta, 10/12/2026, às 12h. Os últimos 7 dias vão de 3/12 12h até
agora; os 7 antes deles, de 26/11 12h até 3/12 12h. As contas são as
combinadas em 2026-12-22 (nota 05 do vault). Todas as mesas são do mestre.

Últimos 7 dias:
- Tormenta, quarta 9/12, 19h–23h: 4 com lugar, 3 vieram (a 4ª faltou).
- Ordem, terça 8/12, 20h–23h30 (3h30, cobra 4h): 2 com lugar, os 2 vieram.
  A jogadora 0 jogou também a Tormenta.
- Catan, segunda 7/12, 14h–17h: 1 com lugar, ninguém veio (não realizada).
- Cancelada, domingo 6/12: tinha um check-in, e não conta.
7 dias antes:
- Antiga, terça 1/12, 19h–23h: 2 com lugar, só a jogadora 0 veio.
Hoje e depois:
- Hoje, 10/12, 19h–23h: 2 com lugar. Sábado, 12/12: 1 com lugar, 1 na espera.
"""

from datetime import timedelta
from decimal import Decimal

from django.db import connection
from django.test.utils import CaptureQueriesContext

from mesas import services
from mesas.models import Inscricao, Loja, Mesa
from mesas.services import Barra

from .base import LojaTestCase, as_

AGORA = as_(12)


def dia(n, hora, minuto=0):
    """N dias depois de quinta, 10/12 (negativo = antes), no horário dado."""
    return as_(hora, minuto) + timedelta(days=n)


class PainelTestCase(LojaTestCase):
    def setUp(self):
        j = self.jogadores
        self.tormenta = self.mesa('Tormenta', dia(-1, 19), dia(-1, 23), vieram=j[0:3], faltaram=j[3:4])
        self.ordem = self.mesa('Ordem', dia(-2, 20), dia(-2, 23, 30), vieram=[j[4], j[0]])
        self.catan = self.mesa('Catan', dia(-3, 14), dia(-3, 17), faltaram=[j[5]])
        self.cancelada = self.mesa('Cancelada', dia(-4, 15), dia(-4, 18), vieram=[j[6]], status=Mesa.Status.CANCELADA)
        self.antiga = self.mesa('Antiga', dia(-9, 19), dia(-9, 23), vieram=[j[0]], faltaram=[j[7]])
        self.hoje = self.mesa('Hoje', dia(0, 19), dia(0, 23), faltaram=j[8:10])
        self.sabado = self.mesa('Sábado', dia(2, 15), dia(2, 19), faltaram=[j[10]], vagas=1)
        Inscricao.objects.create(mesa=self.sabado, usuario=j[11], status=Inscricao.Status.ESPERA)

    def mesa(self, titulo, inicio, fim, vieram=(), faltaram=(), **extra):
        mesa = self.criar_mesa(inicio, fim, titulo=titulo, **extra)
        for pessoa in vieram:
            Inscricao.objects.create(mesa=mesa, usuario=pessoa, status=Inscricao.Status.CONFIRMADO,
                                     checkin_em=inicio - timedelta(minutes=10))
        for pessoa in faltaram:
            Inscricao.objects.create(mesa=mesa, usuario=pessoa, status=Inscricao.Status.CONFIRMADO)
        return mesa

    def painel(self, loja=None):
        return services.painel_da_loja(loja or self.loja, agora=AGORA)


class NumerosDaSemanaTests(PainelTestCase):
    def test_mesa_realizada_e_horas_de_mesa(self):
        ultimos = self.painel().ultimos
        self.assertEqual(ultimos.realizadas, 2)  # o Catan, sem ninguém, não conta
        self.assertEqual(ultimos.horas, timedelta(hours=7, minutes=30))  # 4h + 3h30

    def test_valor_por_hora_de_mesa_com_a_hora_comecada_inteira(self):
        # R$ 20 × (4h + 4h): a Ordem tem 3h30 e paga 4h.
        self.assertEqual(self.painel().ultimos.valor, Decimal('160.00'))
        self.assertEqual(self.painel().anteriores.valor, Decimal('80.00'))

    def test_presenca_conta_quem_faltou_e_nao_conta_cancelada_nem_quem_organiza(self):
        ultimos = self.painel().ultimos
        # Tormenta 3 de 4, Ordem 2 de 2, Catan 0 de 1: 5 de 7 = 71%.
        self.assertEqual((ultimos.vieram, ultimos.com_lugar, ultimos.presenca), (5, 7, 71))
        self.assertEqual(self.painel().anteriores.presenca, 50)

    def test_presenca_sem_ninguem_com_lugar(self):
        Mesa.objects.update(loja=Loja.objects.create(
            nome='Vazia', slug='vazia', endereco='Rua', cidade='Joinville', lugares=12,
            modelo_cobranca=Loja.ModeloCobranca.CONSUMO,
        ))
        self.assertIsNone(self.painel().ultimos.presenca)  # a página mostra "—"

    def test_pessoas_contam_uma_vez_e_quem_organiza_conta(self):
        # Tormenta: j0, j1, j2 + mestre; Ordem: j4, j0 + mestre → 5 pessoas.
        self.assertEqual(self.painel().ultimos.pessoas, 5)
        self.assertEqual(self.painel().anteriores.pessoas, 2)  # j0 + mestre

    def test_pela_primeira_vez(self):
        # A jogadora 0 e o mestre já tinham vindo na Antiga: novas são j1, j2 e j4.
        self.assertEqual(self.painel().ultimos.novas, 3)

    def test_entrada_uma_por_pessoa_por_dia(self):
        Loja.objects.filter(pk=self.loja.pk).update(modelo_cobranca=Loja.ModeloCobranca.ENTRADA,
                                                      preco_entrada=Decimal('15.00'))
        # A jogadora 0 e o mestre jogam de novo na quarta de manhã: no mesmo dia, entrada já paga.
        self.mesa('Manhã', dia(-1, 9), dia(-1, 12), vieram=[self.jogadores[0]])
        ultimos = self.painel(Loja.objects.get(pk=self.loja.pk)).ultimos
        # Quarta: j0, j1, j2, mestre (4). Terça: j4, j0, mestre (3). Total: 7 entradas.
        self.assertEqual((ultimos.entradas, ultimos.valor), (7, Decimal('105.00')))

    def test_so_consumo_mostra_o_tempo_na_loja_sem_valor(self):
        Loja.objects.filter(pk=self.loja.pk).update(modelo_cobranca=Loja.ModeloCobranca.CONSUMO, preco_hora=None)
        ultimos = self.painel(Loja.objects.get(pk=self.loja.pk)).ultimos
        self.assertIsNone(ultimos.valor)
        # Tormenta 4h × 4 pessoas + Ordem 3h30 × 3 pessoas = 26h30.
        self.assertEqual(ultimos.horas_de_pessoas, timedelta(hours=26, minutes=30))


class HojeEProximosTests(PainelTestCase):
    def test_hoje_com_quem_chegou(self):
        hoje = self.painel().hoje
        self.assertEqual([(item.mesa, item.vieram, item.com_lugar) for item in hoje], [(self.hoje, 0, 2)])

    def test_mesa_que_acabou_hoje_sai_de_hoje(self):
        self.mesa('Manhã de hoje', dia(0, 8), dia(0, 11), vieram=[self.jogadores[0]])
        self.assertEqual([item.mesa for item in self.painel().hoje], [self.hoje])

    def test_proximos_7_dias(self):
        painel = self.painel()
        # Hoje 19h e sábado: 2 + 1 com lugar, 1 na espera.
        self.assertEqual((painel.proximas, painel.inscritos, painel.na_espera), (2, 3, 1))


class MesasRecentesTests(PainelTestCase):
    def test_da_mais_recente_para_a_mais_antiga_com_as_canceladas(self):
        recentes = self.painel().recentes
        self.assertEqual([item.mesa for item in recentes], [self.tormenta, self.ordem, self.catan, self.cancelada])
        self.assertEqual((recentes[0].vieram, recentes[0].com_lugar), (3, 4))  # "3 de 4 vieram"
        self.assertFalse(recentes[2].realizada)  # "Ninguém fez check-in"


class MaisCheiosTests(PainelTestCase):
    def test_pessoas_por_dia_da_semana_e_por_horario(self):
        painel = self.painel()
        # Terça: Ordem (3) + Antiga (2) = 5; quarta: Tormenta (4). O Catan não aconteceu.
        self.assertEqual([(b.rotulo, b.pessoas) for b in painel.dias if b.pessoas], [('Terça', 5), ('Quarta', 4)])
        self.assertEqual(painel.dias[1], Barra('Terça', 5, 100))
        self.assertEqual(painel.dias[2], Barra('Quarta', 4, 80))
        self.assertEqual(len(painel.dias), 7)
        self.assertEqual(painel.horarios, [Barra('19h', 6, 100), Barra('20h', 3, 50)])

    def test_so_as_ultimas_4_semanas(self):
        self.mesa('Velha', dia(-29, 19), dia(-29, 23), vieram=self.jogadores[0:3])
        self.assertEqual(self.painel().horarios, [Barra('19h', 6, 100), Barra('20h', 3, 50)])


class ConsultasDoPainelTests(PainelTestCase):
    def test_o_numero_de_consultas_nao_cresce_com_as_mesas(self):
        with CaptureQueriesContext(connection) as antes:
            self.painel()
        for n in range(5):
            self.mesa(f'Extra {n}', dia(-5, 9 + 2 * n), dia(-5, 10 + 2 * n), vieram=[self.jogadores[n]])
        with CaptureQueriesContext(connection) as depois:
            self.painel()
        self.assertEqual(len(antes), len(depois))
        self.assertLessEqual(len(depois), 6)
