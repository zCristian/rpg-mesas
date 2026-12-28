"""Testes dos números do painel da loja (mesas/painel.py, M4).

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
Bem antes:
- Primeira, há 190 dias, de outras duas pessoas: a loja já usava o app em todos
  os períodos. A LojaNovaTests é o contrário: a primeira mesa é a Antiga.
Hoje e depois:
- Hoje, 10/12, 19h–23h: 2 com lugar. Sábado, 12/12: 1 com lugar, 1 na espera.
"""

from datetime import time, timedelta
from decimal import Decimal
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.db import connection
from django.test.utils import CaptureQueriesContext

from mesas.models import DataDiferente, EventoLoja, HorarioDaSemana, Inscricao, Jogo, Loja, Mesa
from mesas.painel import (
    PERIODO_PADRAO, PERIODOS, Celula, Variacao, _de_costume, _mais_cheios, _mapa_de_calor, _medias, painel_da_loja,
    periodo_por_semanas, variacao,
)

from mesas.services import mesas_que_precisam_de_gente

from .base import LojaTestCase, as_

AGORA = as_(12)


def dia(n, hora, minuto=0):
    """N dias depois de quinta, 10/12 (negativo = antes), no horário dado."""
    return as_(hora, minuto) + timedelta(days=n)


def _item(mesa):
    """O mínimo que o `_de_costume` olha."""
    return SimpleNamespace(mesa=mesa)


class PainelTestCase(LojaTestCase):
    loja_nova = False

    def setUp(self):
        j = self.jogadores
        if not self.loja_nova:
            pioneiro, pioneira = (get_user_model().objects.create(username=nome) for nome in ('pioneiro', 'pioneira'))
            self.mesa('Primeira', dia(-190, 19), dia(-190, 23), vieram=[pioneira], organizador=pioneiro)
        self.tormenta = self.mesa('Tormenta', dia(-1, 19), dia(-1, 23), vieram=j[0:3], faltaram=j[3:4])
        self.ordem = self.mesa('Ordem', dia(-2, 20), dia(-2, 23, 30), vieram=[j[4], j[0]])
        self.mesa_catan = self.mesa('Catan', dia(-3, 14), dia(-3, 17), faltaram=[j[5]])
        self.cancelada = self.mesa('Cancelada', dia(-4, 15), dia(-4, 18), vieram=[j[6]], status=Mesa.Status.CANCELADA)
        self.antiga = self.mesa('Antiga', dia(-9, 19), dia(-9, 23), vieram=[j[0]], faltaram=[j[7]])
        self.hoje = self.mesa('Hoje', dia(0, 19), dia(0, 23), faltaram=j[8:10])
        self.sabado = self.mesa('Sábado', dia(2, 15), dia(2, 19), faltaram=[j[10]], vagas=1)
        Inscricao.objects.create(mesa=self.sabado, usuario=j[11], status=Inscricao.Status.ESPERA)

    def mesa(self, titulo, inicio, fim, vieram=(), faltaram=(), espera=(), **extra):
        mesa = self.criar_mesa(inicio, fim, titulo=titulo, **extra)
        for pessoa in espera:
            Inscricao.objects.create(mesa=mesa, usuario=pessoa, status=Inscricao.Status.ESPERA)
        for pessoa in vieram:
            Inscricao.objects.create(mesa=mesa, usuario=pessoa, status=Inscricao.Status.CONFIRMADO,
                                     checkin_em=inicio - timedelta(minutes=10))
        for pessoa in faltaram:
            Inscricao.objects.create(mesa=mesa, usuario=pessoa, status=Inscricao.Status.CONFIRMADO)
        return mesa

    def painel(self, loja=None, semanas=1):
        periodo = next(p for p in PERIODOS if p.semanas == semanas)
        return painel_da_loja(loja or self.loja, periodo, agora=AGORA)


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
        self.assertEqual([item.mesa for item in recentes], [self.tormenta, self.ordem, self.mesa_catan, self.cancelada])
        self.assertEqual((recentes[0].vieram, recentes[0].com_lugar), (3, 4))  # "3 de 4 vieram"
        self.assertFalse(recentes[2].realizada)  # "Ninguém fez check-in"

    def sem_checkin(self):
        return [item.mesa.titulo for item in self.painel().sem_checkin]

    def test_avisa_a_mesa_com_gente_em_que_ninguem_fez_checkin(self):
        # Só o Catan: na Tormenta alguém veio, a Cancelada não conta e a de hoje ainda não acabou.
        self.assertEqual(self.sem_checkin(), ['Catan'])
        Inscricao.objects.filter(mesa=self.mesa_catan).update(checkin_em=self.mesa_catan.inicio)
        self.assertEqual(self.sem_checkin(), [])

    def test_nao_avisa_a_mesa_sem_ninguem_com_lugar_nem_a_de_mais_de_7_dias(self):
        self.mesa('Só quem organiza', dia(-1, 10), dia(-1, 12))
        self.mesa('Há 8 dias', dia(-8, 15), dia(-8, 18), faltaram=[self.jogadores[1]])
        self.assertEqual(self.sem_checkin(), ['Catan'])

    def test_a_mesa_so_entra_no_aviso_quando_acaba(self):
        self.mesa('Agora mesmo', AGORA - timedelta(hours=1), AGORA + timedelta(minutes=1), faltaram=[self.jogadores[1]])
        self.mesa('Acabou agora', AGORA - timedelta(hours=2), AGORA, faltaram=[self.jogadores[2]])
        self.assertEqual(self.sem_checkin(), ['Acabou agora', 'Catan'])


def celula(painel, dia, horario):
    """A célula do mapa de calor: celula(painel, 'Qua', '19h')."""
    linha = next(linha for linha in painel.mapa.linhas if linha.dia == dia)
    return linha.celulas[painel.mapa.horarios.index(horario)]


class MapaDeCalorTests(PainelTestCase):
    def test_pessoas_por_dia_da_semana_e_horario_de_inicio(self):
        mapa = self.painel().mapa
        # Em 4 semanas, terça: Antiga às 19h (2) e Ordem às 20h (3); quarta: Tormenta às 19h (4).
        # Por semana, dá 0,5, 0,75 e 1: todas arredondam para 1. O Catan não aconteceu.
        self.assertEqual(mapa.horarios, ['19h', '20h'])
        self.assertEqual([linha.dia for linha in mapa.linhas], ['Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom'])
        self.assertEqual(mapa.linhas[1].celulas, [Celula(1, 4), Celula(1, 4)])
        self.assertEqual(mapa.linhas[2].celulas, [Celula(1, 4), Celula(0, 0)])
        self.assertEqual(mapa.linhas[0].celulas, [Celula(0, 0), Celula(0, 0)])  # dia vazio continua no mapa

    def test_o_numero_e_a_media_por_semana(self):
        # 24 pessoas em quatro quintas são 6 por quinta (decisão de 2026-12-23). Meia pessoa sobe.
        self.assertEqual(_medias({(3, 19): 24, (4, 19): 23, (1, 19): 19, (5, 14): 18, (5, 18): 8}, 4),
                         {(3, 19): 6, (4, 19): 6, (1, 19): 5, (5, 14): 5, (5, 18): 2})

    def test_menos_de_uma_pessoa_por_semana(self):
        # 2 pessoas em 12 semanas: a célula não fica vazia nem mostra 0.
        mapa = _mapa_de_calor(_medias({(3, 19): 48, (5, 14): 2}, 12), 12)
        sabado = mapa.linhas[5].celulas[0]
        self.assertEqual((sabado.nivel, sabado.texto), (1, '<1'))
        self.assertEqual((mapa.linhas[3].celulas[1].texto, mapa.linhas[0].celulas[0].texto), ('4', ''))

    def test_tom_e_o_quarto_mais_proximo_da_mais_cheia(self):
        # Com 24 na mais cheia: 1 a 8 → 1, 9 a 14 → 2, 15 a 20 → 3, 21 a 24 → 4.
        pessoas = [1, 8, 9, 14, 15, 20, 21, 24]
        mapa = _mapa_de_calor({(0, 10 + n): p for n, p in enumerate(pessoas)}, 4)
        self.assertEqual([c.nivel for c in mapa.linhas[0].celulas], [1, 1, 2, 2, 3, 3, 4, 4])

    def test_fora_do_costume_fica_no_tom_mais_claro(self):
        medias = {(1, 19): 4, (2, 19): 5, (3, 19): 2}
        mapa = _mapa_de_calor(medias, 4, {(1, 19), (3, 19)})
        self.assertEqual([mapa.linhas[d].celulas[0] for d in (1, 2, 3)], [Celula(4, 4), Celula(5, 1), Celula(2, 2)])
        self.assertTrue(mapa.fora_do_costume)

    def test_so_as_ultimas_4_semanas(self):
        self.mesa('Velha', dia(-29, 14), dia(-29, 18), vieram=self.jogadores[0:3])  # quarta, 11/11
        self.assertEqual(self.painel().mapa.horarios, ['19h', '20h'])  # sem a das 14h
        self.assertEqual(self.painel().mapa.semanas, 4)

    def test_sem_mesas_realizadas_sem_mapa(self):
        Inscricao.objects.update(checkin_em=None)
        self.assertIsNone(self.painel().mapa)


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


class PeriodoTests(PainelTestCase):
    """7 dias, 4 (padrão) ou 12 semanas, sempre comparados com o período de mesmo tamanho antes."""

    def test_periodo_pelo_endereco(self):
        self.assertEqual(periodo_por_semanas('4').semanas, 4)
        self.assertEqual(periodo_por_semanas('12').semanas, 12)
        for valor in (None, '', '30', 'abc'):
            self.assertEqual(periodo_por_semanas(valor), PERIODO_PADRAO)
        self.assertEqual(periodo_por_semanas('1').semanas, 1)
        self.assertEqual(PERIODO_PADRAO.semanas, 4)

    def test_4_semanas_juntam_as_mesas_das_ultimas_4_semanas(self):
        ultimos = self.painel(semanas=4).ultimos
        # Tormenta (4h), Ordem (3h30) e Antiga (4h); o Catan não aconteceu.
        self.assertEqual((ultimos.realizadas, ultimos.horas), (3, timedelta(hours=11, minutes=30)))
        # Ninguém tinha vindo antes: j0, j1, j2, j4 e o mestre estrearam no período.
        self.assertEqual((ultimos.pessoas, ultimos.novas), (5, 5))

    def test_sem_mesas_no_periodo_anterior_nao_ha_comparacao(self):
        self.assertIsNone(self.painel(semanas=4).anteriores)  # nada entre 8 e 4 semanas atrás
        self.antiga.delete()
        self.assertIsNone(self.painel().anteriores)  # nada entre 14 e 7 dias atrás

    def test_compara_com_as_4_semanas_antes(self):
        self.mesa('Bem antiga', dia(-40, 19), dia(-40, 23), vieram=[self.jogadores[0]])
        anteriores = self.painel(semanas=4).anteriores
        self.assertEqual((anteriores.realizadas, anteriores.pessoas, anteriores.novas), (1, 2, 2))
        # j0 e o mestre estrearam na Bem antiga: nas últimas 4 semanas, eles já não são novos.
        self.assertEqual(self.painel(semanas=4).ultimos.novas, 3)

    def test_quem_veio_antes_da_janela_nao_e_novo(self):
        # A janela de 7 dias olha 4 semanas para trás (os mais cheios); a de 12 semanas, 24.
        # j1 jogou, e o mestre organizou, uma mesa de 200 dias atrás.
        self.mesa('Muito antiga', dia(-200, 19), dia(-200, 23), vieram=[self.jogadores[1]])
        self.assertEqual(self.painel().ultimos.novas, 2)  # j0 e o mestre vieram na Antiga: só j2 e j4
        self.assertEqual(self.painel(semanas=12).ultimos.novas, 3)  # a Antiga entra no período: j0, j2 e j4

    def test_mais_cheios_no_periodo_com_no_minimo_4_semanas(self):
        self.mesa('Velha', dia(-29, 14), dia(-29, 18), vieram=self.jogadores[0:12])
        self.assertEqual((self.painel().semanas_do_costume, self.painel(semanas=4).semanas_do_costume), (4, 4))
        self.assertNotIn('14h', self.painel(semanas=4).mapa.horarios)
        painel = self.painel(semanas=12)
        self.assertEqual((painel.semanas_do_costume, painel.mapa.semanas), (12, 12))
        self.assertEqual(celula(painel, 'Qua', '14h').pessoas, 1)  # a Velha entra: 13 pessoas em 12 semanas

    def test_hoje_proximos_e_recentes_nao_mudam_com_o_periodo(self):
        sete, doze = self.painel(), self.painel(semanas=12)
        self.assertEqual([i.mesa for i in sete.recentes], [i.mesa for i in doze.recentes])
        self.assertEqual([i.mesa for i in sete.hoje], [i.mesa for i in doze.hoje])
        self.assertEqual((sete.proximas, sete.inscritos, sete.na_espera), (doze.proximas, doze.inscritos, doze.na_espera))


class OrganizadoresTests(PainelTestCase):
    """O mestre e a Rita organizam; a pessoa nova conta para quem organizou a 1ª mesa dela na loja."""

    def setUp(self):
        super().setUp()
        j = self.jogadores
        self.rita = get_user_model().objects.create(username='rita', first_name='Rita', last_name='Prado')
        # Terça, 8/12, 14h–17h: j1 estreia aqui, um dia antes de jogar a Tormenta do mestre.
        self.mesa('Catan da Rita', dia(-2, 14), dia(-2, 17), vieram=[j[5], j[1]], organizador=self.rita, jogo=self.catan)
        # A Rita joga a Tormenta, mas já tinha vindo (organizando): não é nova para o mestre.
        Inscricao.objects.create(mesa=self.tormenta, usuario=self.rita, status=Inscricao.Status.CONFIRMADO,
                                 checkin_em=dia(-1, 18, 50))

    def test_quem_trouxe_mais_gente_primeiro(self):
        mestre, rita = self.painel().organizadores
        self.assertEqual((mestre.pessoa, rita.pessoa), (self.mestre, self.rita))
        # Tormenta (j0, j1, j2, Rita) e Ordem (j4, j0): 5 pessoas. Novas, só j2 e j4: j0 veio
        # na Antiga, j1 estreou na mesa da Rita e a Rita estreou organizando. O Catan não aconteceu.
        self.assertEqual((mestre.mesas, mestre.horas, mestre.valor, mestre.trouxe, mestre.novas),
                         (2, timedelta(hours=7, minutes=30), Decimal('160.00'), 5, 2))
        # A Rita trouxe j5 e j1, os dois pela 1ª vez; ela mesma não conta. 3h a R$ 20.
        self.assertEqual((rita.mesas, rita.horas, rita.valor, rita.trouxe, rita.novas),
                         (1, timedelta(hours=3), Decimal('60.00'), 2, 2))

    def test_quem_ja_vinha_e_quem_estreou(self):
        mestre, rita = self.painel(semanas=4).organizadores
        self.assertEqual((mestre.ja_vinham, rita.ja_vinham), (mestre.trouxe - 3, 0))
        # Em 4 semanas, a estreia de j0 (a Antiga, do mestre) entra no período.
        self.assertEqual(mestre.novas, 3)

    def test_valor_so_na_cobranca_por_hora_de_mesa(self):
        Loja.objects.filter(pk=self.loja.pk).update(modelo_cobranca=Loja.ModeloCobranca.ENTRADA,
                                                      preco_entrada=Decimal('15.00'))
        organizadores = self.painel(Loja.objects.get(pk=self.loja.pk)).organizadores
        self.assertEqual([o.valor for o in organizadores], [None, None])

    def test_sem_mesa_realizada_nao_aparece(self):
        self.assertEqual(self.painel(semanas=1).organizadores[1].pessoa, self.rita)
        Inscricao.objects.filter(mesa__titulo='Catan da Rita').update(checkin_em=None)
        self.assertEqual([o.pessoa for o in self.painel().organizadores], [self.mestre])


class JogosTests(PainelTestCase):
    """Os jogos do período e os sinais de gargalo. As mesas do PainelTestCase são de Tormenta20 (RPG).

    Catan nos últimos 7 dias:
    - A, segunda 7/12, 19h–22h (mestre): j5 e j6 vieram; j7 e j8 ficaram na espera;
    - B, segunda 7/12, 20h–23h (Rita), ao mesmo tempo que A: j9 veio; j10 ficou na espera;
    - C, sábado 5/12, 14h–17h (mestre): j5 e j6; D, sexta 4/12, 14h–17h (mestre): j5.
    """

    def setUp(self):
        super().setUp()
        j = self.jogadores
        self.rita = get_user_model().objects.create(username='rita', first_name='Rita')
        catan = {'jogo': self.catan}
        self.mesa('Catan A', dia(-3, 19), dia(-3, 22), vieram=[j[5], j[6]], espera=[j[7], j[8]], **catan)
        self.mesa('Catan B', dia(-3, 20), dia(-3, 23), vieram=[j[9]], espera=[j[10]], organizador=self.rita, **catan)
        self.mesa('Catan C', dia(-5, 14), dia(-5, 17), vieram=[j[5], j[6]], **catan)
        self.mesa('Catan D', dia(-6, 14), dia(-6, 17), vieram=[j[5]], **catan)

    def do_jogo(self, nome, semanas=1):
        return next(item for item in self.painel(semanas=semanas).jogos if item.jogo.nome == nome)

    def test_mesas_pessoas_e_horas_por_jogo(self):
        jogos = self.painel().jogos
        # Os dois juntaram 5 pessoas; o Catan vem antes por ter mais mesas.
        self.assertEqual([item.jogo.nome for item in jogos], ['Catan', 'Tormenta20'])
        catan, tormenta = jogos
        # Catan: j5, j6, j9, o mestre e a Rita; 4 mesas de 3h.
        self.assertEqual((catan.mesas, catan.pessoas, catan.horas), (4, 5, timedelta(hours=12)))
        self.assertEqual((tormenta.mesas, tormenta.pessoas, tormenta.horas), (2, 5, timedelta(hours=7, minutes=30)))

    def test_ficaram_de_fora(self):
        catan = self.do_jogo('Catan')
        self.assertEqual((catan.com_fila, catan.de_fora), (2, 3))  # A (2) e B (1)
        # Quem saiu da espera não conta.
        Inscricao.objects.filter(mesa__titulo='Catan B', status=Inscricao.Status.ESPERA).update(
            status=Inscricao.Status.CANCELADO)
        self.assertEqual((self.do_jogo('Catan').com_fila, self.do_jogo('Catan').de_fora), (1, 2))

    def test_mesa_sem_ninguem_mas_com_fila_conta(self):
        # Lotou pela espera, mas ninguém fez check-in: a fila mostra a procura.
        self.mesa('Catan E', dia(-2, 9), dia(-2, 12), faltaram=[self.jogadores[11]], espera=[self.jogadores[3]],
                  jogo=self.catan)
        catan = self.do_jogo('Catan')
        self.assertEqual((catan.mesas, catan.com_fila, catan.de_fora), (4, 3, 4))

    def test_ao_mesmo_tempo_so_no_tabuleiro(self):
        self.assertEqual(self.do_jogo('Catan').ao_mesmo_tempo, 2)  # A e B na segunda à noite
        self.assertEqual(self.do_jogo('Tormenta20').ao_mesmo_tempo, 0)  # RPG: sem exemplar da loja

    def test_quem_repetiu_o_jogo(self):
        # j5 jogou na sexta, no sábado e na segunda; o mestre organizou nos três dias. j6, só dois.
        self.assertEqual(self.do_jogo('Catan').repetiram, 2)
        # Duas mesas no mesmo dia contam como uma vez.
        self.mesa('Catan cedo', dia(-3, 9), dia(-3, 12), vieram=[self.jogadores[6]], jogo=self.catan)
        self.assertEqual(self.do_jogo('Catan').repetiram, 2)

    def test_tabuleiro_variados_sem_os_sinais_de_exemplar(self):
        variados = Jogo.objects.create(nome='Jogos de tabuleiro variados', slug='tabuleiro-variados',
                                       tipo=Jogo.Tipo.TABULEIRO, variados=True)
        j = self.jogadores
        for n, dia_ in enumerate([-6, -5, -4]):  # j11 em três dias, e duas mesas juntas no último
            self.mesa(f'Tarde {n}', dia(dia_, 9), dia(dia_, 12), vieram=[j[11]], jogo=variados, espera=[j[3]])
        self.mesa('Tarde junto', dia(-4, 10), dia(-4, 12), vieram=[j[10]], organizador=self.rita, jogo=variados)
        item = self.do_jogo('Jogos de tabuleiro variados')
        self.assertEqual((item.mesas, item.pessoas, item.de_fora), (4, 4, 3))  # a fila continua valendo
        self.assertEqual((item.ao_mesmo_tempo, item.repetiram), (0, 0))

    def test_rpg_e_tabuleiro(self):
        rpg, tabuleiro = self.painel().tipos
        self.assertEqual((rpg.rotulo, rpg.mesas, rpg.pessoas, rpg.horas), ('RPG', 2, 5, timedelta(hours=7, minutes=30)))
        self.assertEqual((tabuleiro.rotulo, tabuleiro.mesas, tabuleiro.pessoas), ('Tabuleiro', 4, 5))
        # A barra dividida: a parte de cada um nas horas de mesa, com a cor pela chave.
        partes = round(100 * rpg.horas / (rpg.horas + tabuleiro.horas))
        self.assertEqual((rpg.chave, rpg.parte, tabuleiro.chave, tabuleiro.parte),
                         ('rpg', partes, 'tabuleiro', 100 - partes))

    def test_aviso_de_mesas_ao_mesmo_tempo_nos_proximos_7_dias(self):
        j = self.jogadores
        outra = get_user_model().objects.create(username='outra')
        # Sexta, 11/12: Catan das 19h às 22h, das 20h às 23h e das 21h à 0h; às 21h são 3.
        self.mesa('Catan 1', dia(1, 19), dia(1, 22), faltaram=[j[0]], jogo=self.catan)
        self.mesa('Catan 2', dia(1, 20), dia(1, 23), faltaram=[j[1]], jogo=self.catan, organizador=self.rita)
        self.mesa('Catan 3', dia(1, 21), dia(2, 0), faltaram=[j[2]], jogo=self.catan, organizador=outra)
        # Duas de Tormenta (RPG) juntas não precisam de exemplar da loja.
        self.mesa('Tormenta junto', dia(0, 20), dia(0, 22), faltaram=[j[3]], organizador=self.rita)
        avisos = self.painel().ao_mesmo_tempo
        self.assertEqual([(aviso.jogo, aviso.quando, aviso.mesas) for aviso in avisos], [(self.catan, dia(1, 21), 3)])

    def test_mesas_que_so_encostam_nao_estao_juntas(self):
        self.mesa('Catan 1', dia(1, 14), dia(1, 17), faltaram=[self.jogadores[0]], jogo=self.catan)
        self.mesa('Catan 2', dia(1, 17), dia(1, 20), faltaram=[self.jogadores[1]], jogo=self.catan, organizador=self.rita)
        self.assertEqual(self.painel().ao_mesmo_tempo, [])
        # Com mais uma em cada horário, são dois avisos: às 14h e às 17h.
        outra = get_user_model().objects.create(username='outra')
        self.mesa('Catan 3', dia(1, 14), dia(1, 17), faltaram=[self.jogadores[2]], jogo=self.catan, organizador=outra)
        self.mesa('Catan 4', dia(1, 17), dia(1, 20), faltaram=[self.jogadores[3]], jogo=self.catan, organizador=outra)
        self.assertEqual([(aviso.quando, aviso.mesas) for aviso in self.painel().ao_mesmo_tempo],
                         [(dia(1, 14), 2), (dia(1, 17), 2)])


class FrequenciaTests(PainelTestCase):
    """Nas últimas 4 semanas, j0 jogou a Antiga (1/12), a Ordem (8/12) e a Tormenta (9/12), as três do mestre."""

    def test_quem_voltou(self):
        frequencia = self.painel().frequencia
        # 5 pessoas (j0, j1, j2, j4 e o mestre); voltaram j0 e o mestre: 40%.
        self.assertEqual((frequencia.pessoas, frequencia.voltaram, frequencia.percentual), (5, 2, 40))

    def test_em_7_dias_olha_4_semanas(self):
        # Quem vem toda quarta aparece uma vez só em 7 dias, e mesmo assim voltou (decisão de 2026-12-23).
        self.mesa('Tormenta, semana passada', dia(-8, 19), dia(-8, 23), vieram=self.jogadores[1:3])
        frequencia = self.painel().frequencia
        self.assertEqual((frequencia.pessoas, frequencia.voltaram, frequencia.percentual), (5, 4, 80))  # j4 não
        self.assertEqual(frequencia, self.painel(semanas=4).frequencia)

    def test_mais_frequentes_contam_so_os_dias_jogando(self):
        frequentes = self.painel().frequencia.frequentes
        self.assertEqual([(f.pessoa, f.dias) for f in frequentes], [(self.jogadores[0], 3)])  # o mestre só organizou

    def test_duas_mesas_no_mesmo_dia_contam_uma_vez(self):
        self.mesa('Manhã', dia(-1, 9), dia(-1, 12), vieram=[self.jogadores[1]])  # j1 já jogou na quarta
        frequencia = self.painel().frequencia
        self.assertEqual((frequencia.voltaram, len(frequencia.frequentes)), (2, 1))

    def test_ate_5_de_quem_mais_veio_para_quem_menos(self):
        j = self.jogadores
        self.mesa('Sexta', dia(-6, 19), dia(-6, 23), vieram=j[5:12])
        self.mesa('Sábado', dia(-5, 19), dia(-5, 23), vieram=j[5:12])
        self.mesa('Domingo', dia(-4, 9), dia(-4, 12), vieram=[j[11]])
        frequencia = self.painel().frequencia
        # j0 e j11 em 3 dias; j5 a j10 em 2, pelo nome (sem nome cadastrado: o usuário).
        self.assertEqual([(f.pessoa.username, f.dias) for f in frequencia.frequentes],
                         [('jogador0', 3), ('jogador11', 3), ('jogador10', 2), ('jogador5', 2), ('jogador6', 2)])
        self.assertEqual((frequencia.pessoas, frequencia.voltaram), (12, 9))


class PrimeiraVisitaTests(PainelTestCase):
    """Quem estreou voltou em até 14 dias? Hoje é 10/12: a última estreia que conta é a de 25/11 (há 15 dias)."""

    def setUp(self):
        super().setUp()
        self.ana, self.caio = (get_user_model().objects.create(username=nome) for nome in ('ana', 'caio'))

    def voltaram(self, semanas=1):
        primeira = self.painel(semanas=semanas).primeira_visita
        return primeira and (primeira.voltaram, primeira.pessoas)

    def estreia(self, ha, *pessoas):
        """Uma mesa há `ha` dias. Quem organiza é o pioneiro, que já tinha vindo: só os jogadores estreiam."""
        pioneiro = get_user_model().objects.get(username='pioneiro')
        self.mesa(f'Há {ha}', dia(-ha, 19), dia(-ha, 22), vieram=pessoas, organizador=pioneiro)

    def test_sem_estreias_com_o_prazo_inteiro_nao_aparece(self):
        self.assertIsNone(self.voltaram())  # as do cenário são de 1/12 para cá

    def test_ana_voltou_em_10_dias_e_caio_nao(self):
        self.estreia(20, self.ana, self.caio)
        self.estreia(10, self.ana)
        self.assertEqual(self.voltaram(), (1, 2))

    def test_o_14o_dia_vale_e_o_15o_nao(self):
        self.estreia(20, self.ana, self.caio)
        self.estreia(6, self.ana)
        self.estreia(5, self.caio)
        self.assertEqual(self.voltaram(), (1, 2))

    def test_quem_ainda_esta_no_prazo_nao_entra(self):
        self.estreia(14, self.ana)
        self.assertIsNone(self.voltaram())
        self.estreia(15, self.caio)
        self.assertEqual(self.voltaram(), (0, 1))

    def test_outra_mesa_no_mesmo_dia_nao_e_voltar(self):
        self.estreia(20, self.ana)
        self.mesa('Manhã', dia(-20, 9), dia(-20, 12), vieram=[self.ana],
                  organizador=get_user_model().objects.get(username='pioneiro'))
        self.assertEqual(self.voltaram(), (0, 1))

    def test_voltar_organizando_conta(self):
        self.estreia(20, self.ana)
        self.mesa('Da Ana', dia(-10, 14), dia(-10, 17), vieram=[self.caio], organizador=self.ana)
        self.assertEqual(self.voltaram(), (1, 1))

    def test_4_semanas_de_estreias_e_12_no_periodo_maior(self):
        self.estreia(42, self.ana)  # 29/10, o primeiro dia das 4 semanas
        self.estreia(43, self.caio)
        primeira = self.painel().primeira_visita
        self.assertEqual((f'{primeira.de:%d/%m}', f'{primeira.ate:%d/%m}', primeira.pessoas), ('29/10', '25/11', 1))
        self.assertEqual(self.voltaram(semanas=12), (0, 2))


class OrigensTests(PainelTestCase):
    """Como as pessoas que vieram nos últimos 7 dias acharam a mesa."""

    def origem(self, mesa, pessoa, origem):
        Inscricao.objects.filter(mesa=mesa, usuario=pessoa).update(origem=origem)

    def test_sem_saber_de_ninguem_nao_aparece(self):
        self.assertIsNone(self.painel().origens)

    def test_conta_quem_veio_e_quem_estreou(self):
        j = self.jogadores
        self.origem(self.tormenta, j[0], 'agenda')  # já tinha vindo na Antiga
        self.origem(self.tormenta, j[1], 'agenda')  # estreia
        self.origem(self.tormenta, j[2], 'link')    # estreia
        self.origem(self.tormenta, j[3], 'agenda')  # faltou: não conta
        origens = self.painel().origens             # a Ordem não tem origem: fica fora
        self.assertEqual((origens.agenda, origens.link, origens.novas_da_agenda, origens.novas), (2, 1, 1, 2))
        self.assertEqual([(p.chave, p.parte) for p in origens.partes], [('agenda', 67), ('link', 33)])

    def test_so_de_um_lado_a_barra_tem_uma_parte(self):
        self.origem(self.tormenta, self.jogadores[1], 'link')
        self.assertEqual([(p.chave, p.parte) for p in self.painel().origens.partes], [('link', 100)])


class HorasVaziasTests(PainelTestCase):
    """A loja abre só na quinta, das 14h às 22h. Hoje é quinta: contam as 4 quintas anteriores (12/11 a 3/12)."""

    def setUp(self):
        super().setUp()
        HorarioDaSemana.objects.create(loja=self.loja, dia=3, abre=time(14), fecha=time(22))

    def vazias(self, **extra):
        vazias = self.painel(**extra).vazias
        return vazias.vazias.total_seconds() / 3600, vazias.abertas.total_seconds() / 3600

    def test_sem_horario_cadastrado_nao_aparece(self):
        HorarioDaSemana.objects.all().delete()
        self.assertIsNone(self.painel().vazias)

    def test_duas_mesas_juntas_nao_contam_a_hora_duas_vezes(self):
        j = self.jogadores
        self.mesa('Das 19h', dia(-7, 19), dia(-7, 22), vieram=j[1:2])
        self.mesa('Das 19h30', dia(-7, 19, 30), dia(-7, 21, 30), vieram=j[2:3])
        self.assertEqual(self.vazias(), (29, 32))  # nessa quinta, 5 de 8

    def test_mesa_sem_ninguem_deixa_a_hora_vazia(self):
        self.mesa('Ninguém veio', dia(-7, 19), dia(-7, 22), faltaram=self.jogadores[1:2])
        self.assertEqual(self.vazias(), (32, 32))

    def test_hora_com_evento_nao_e_vazia_mesmo_sem_tirar_lugares(self):
        self.criar_evento(dia(-7, 19), dia(-7, 22), lugares=0)
        self.assertEqual(self.vazias(), (29, 32))

    def test_o_percentual_e_o_do_tempo_em_uso(self):
        self.mesa('Das 14h', dia(-7, 14), dia(-7, 22), vieram=self.jogadores[1:2])
        self.assertEqual(self.painel().vazias.percentual, 25)  # 8 de 32

    def test_dia_fechado_nao_conta(self):
        quinta = (AGORA - timedelta(days=7)).date()
        DataDiferente.objects.create(loja=self.loja, tipo=DataDiferente.Tipo.FECHADA, de=quinta, ate=quinta)
        self.assertEqual(self.vazias(), (24, 24))

    def test_vazias_toda_semana_so_de_2_horas_ou_mais(self):
        # Uma mesa das 15h às 19h numa só das quintas: sobram 14h–15h (curto) e 19h–22h.
        self.mesa('Tarde', dia(-14, 15), dia(-14, 19), vieram=self.jogadores[1:2])
        self.assertEqual(self.painel().vazias.sempre, [('Quinta', '19h–22h')])

    def test_dias_seguidos_iguais_ficam_juntos(self):
        HorarioDaSemana.objects.create(loja=self.loja, dia=4, abre=time(14), fecha=time(22))
        self.assertEqual(self.painel().vazias.sempre, [('Quinta e sexta', '14h–22h')])

    def test_12_semanas_e_as_consultas(self):
        with CaptureQueriesContext(connection) as consultas:
            self.assertEqual(self.vazias(semanas=12)[1], 96)
        self.assertLessEqual(len(consultas), 7)


class PrecisamDeGenteTests(PainelTestCase):
    """Menos da metade das vagas ocupadas, nos próximos 7 dias."""

    def titulos(self):
        return [item.mesa.titulo for item in mesas_que_precisam_de_gente(self.loja, agora=AGORA)]

    def setUp(self):
        super().setUp()
        Mesa.objects.filter(pk=self.hoje.pk).update(vagas=2)  # lotada

    def test_com_1_de_3_aparece_e_com_2_de_4_nao(self):
        j = self.jogadores
        self.mesa('2 de 4', dia(1, 14), dia(1, 17), faltaram=j[0:2], vagas=4)
        self.mesa('1 de 3', dia(3, 14), dia(3, 17), faltaram=j[0:1], vagas=3)
        self.mesa('Vazia', dia(1, 18), dia(1, 21), vagas=1)
        self.assertEqual(self.titulos(), ['Vazia', '1 de 3'])  # a mais próxima primeiro

    def test_nem_a_cancelada_nem_a_que_ja_comecou_nem_a_de_depois(self):
        self.mesa('Cancelada', dia(1, 14), dia(1, 17), status=Mesa.Status.CANCELADA)
        self.mesa('Em andamento', dia(0, 11), dia(0, 14))
        self.mesa('Daqui a 9 dias', dia(9, 14), dia(9, 17))
        self.assertEqual(self.titulos(), [])

    def test_com_a_loja_cheia_nao_adianta_divulgar(self):
        self.mesa('Sem lugar', dia(1, 14), dia(1, 17), vagas=4)
        EventoLoja.objects.create(loja=self.loja, titulo='Torneio', inicio=dia(1, 13), fim=dia(1, 18),
                                  lugares=self.loja.lugares - 1)
        self.assertEqual(self.titulos(), [])


class DemandaTests(PainelTestCase):
    """Nos últimos 7 dias acabaram Tormenta (4 com lugar), Ordem (2) e Catan (1), todas de 10 vagas."""

    def test_vagas_preenchidas(self):
        demanda = self.painel().demanda
        # 7 inscritos em 30 vagas = 23%. A cancelada não conta; o Catan, sem ninguém, conta.
        self.assertEqual((demanda.inscritos, demanda.vagas, demanda.preenchidas), (7, 30, 23))

    def test_sem_mesas_sem_porcentagem(self):
        Mesa.objects.all().delete()
        self.assertIsNone(self.painel().demanda.preenchidas)

    def test_mesas_com_fila_da_maior_para_a_menor(self):
        j = self.jogadores
        cheia = self.mesa('Cheia', dia(-5, 19), dia(-5, 23), vieram=j[0:2], espera=j[2:5], vagas=2)
        outra = self.mesa('Outra', dia(-6, 19), dia(-6, 23), vieram=[j[5]], espera=[j[6]], vagas=1)
        self.assertEqual([item.mesa for item in self.painel().demanda.com_fila], [cheia, outra])
        self.assertEqual(self.painel().demanda.com_fila[0].espera, 3)

    def test_a_contagem_e_de_todas_e_a_lista_para_em_5_e_em_3(self):
        j = self.jogadores
        for n in range(6):  # 6 mesas lotadas, com fila
            self.mesa(f'Cheia {n}', dia(-5, 8 + 2 * n), dia(-5, 9 + 2 * n), vieram=[j[n]], espera=[j[n + 6]], vagas=1)
        self.mesa('Folgada', dia(-6, 9), dia(-6, 12), vieram=[j[0]])
        demanda = self.painel().demanda
        self.assertEqual((len(demanda.com_fila), demanda.total_com_fila, demanda.mais_com_fila), (5, 6, 1))
        # Tormenta, Ordem, Catan e Folgada têm vagas livres.
        self.assertEqual((len(demanda.com_sobra), demanda.total_com_sobra, demanda.mais_com_sobra), (3, 4, 1))

    def test_mesas_com_sobra_de_vagas(self):
        j = self.jogadores
        # Com 2 vagas livres numa mesa de 3, e a loja cheia: sobrou vaga e houve fila.
        meio = self.mesa('Meio cheia', dia(-5, 19), dia(-5, 23), vieram=[j[0]], espera=[j[1]], vagas=3)
        self.mesa('Lotada', dia(-6, 19), dia(-6, 23), vieram=j[2:4], vagas=2)
        com_sobra = self.painel().demanda.com_sobra
        # Catan (9 livres), Ordem (8), Tormenta (6): as três de 10 vagas sobram mais que a de 3.
        self.assertEqual([(item.mesa.titulo, item.livres) for item in com_sobra],
                         [('Catan', 9), ('Ordem', 8), ('Tormenta', 6)])
        self.assertIn(meio, [item.mesa for item in self.painel().demanda.com_fila])


class EvolucaoTests(PainelTestCase):
    """8 blocos de 7 dias até agora (quinta, 10/12, 12h); o último é "os últimos 7 dias"."""

    def test_oito_semanas_da_mais_antiga_para_a_mais_recente(self):
        evolucao = self.painel().evolucao
        self.assertEqual(len(evolucao), 8)
        self.assertEqual((evolucao[0].inicio, evolucao[0].fim), (dia(-56, 12).date(), dia(-49, 12).date()))
        self.assertEqual((evolucao[-1].inicio, evolucao[-1].fim), (dia(-7, 12).date(), dia(0, 12).date()))

    def test_as_do_periodo_ficam_em_destaque(self):
        for semanas, quantas in ((1, 1), (4, 4), (12, 8)):
            destaque = [s.no_periodo for s in self.painel(semanas=semanas).evolucao]
            self.assertEqual(destaque, [False] * (8 - quantas) + [True] * quantas)

    def test_horas_e_pessoas_de_cada_semana(self):
        evolucao = self.painel().evolucao
        # A última semana é igual aos números dos últimos 7 dias; a anterior tem a Antiga.
        ultimos = self.painel().ultimos
        self.assertEqual((evolucao[-1].horas, evolucao[-1].pessoas), (ultimos.horas, ultimos.pessoas))
        self.assertEqual((evolucao[-2].horas, evolucao[-2].pessoas), (timedelta(hours=4), 2))
        self.assertEqual([s.pessoas for s in evolucao[:-2]], [0] * 6)

    def test_alturas_em_relacao_a_maior_semana(self):
        evolucao = self.painel().evolucao
        # 7h30 é a maior; 4h é 53%. 5 pessoas é a maior; 2 é 40%.
        self.assertEqual((evolucao[-1].altura_horas, evolucao[-2].altura_horas, evolucao[0].altura_horas), (100, 53, 0))
        self.assertEqual((evolucao[-1].altura_pessoas, evolucao[-2].altura_pessoas), (100, 40))

    def test_a_oitava_semana_entra_mesmo_no_periodo_de_7_dias(self):
        self.mesa('Velha', dia(-50, 19), dia(-50, 23), vieram=[self.jogadores[0]])
        self.assertEqual(self.painel().evolucao[0].horas, timedelta(hours=4))

    def test_a_semana_mais_alta_tambem_leva_o_numero(self):
        def com_numero(campo):
            return [n for n, semana in enumerate(self.painel().evolucao) if getattr(semana, campo)]

        self.assertEqual(com_numero('maior_em_horas'), [])  # a mais alta é a atual, que já tem o dela
        # Há 2 semanas, 2 mesas de 4h: 8h, mais que as 7h30 de agora. Em pessoas, a atual ainda é a maior.
        self.mesa('Velha', dia(-16, 19), dia(-16, 23), vieram=[self.jogadores[0]])
        self.mesa('Velha 2', dia(-17, 19), dia(-17, 23), vieram=[self.jogadores[0]])
        self.assertEqual((com_numero('maior_em_horas'), com_numero('maior_em_pessoas')), ([5], []))
        # Empate entre duas semanas: só a mais recente.
        for d in (-23, -24):
            self.mesa('Mais velha', dia(d, 19), dia(d, 23), vieram=[self.jogadores[0]])
        self.assertEqual(com_numero('maior_em_horas'), [5])

    def test_sem_mesas_tudo_zero(self):
        Mesa.objects.all().delete()
        self.assertEqual({(s.altura_horas, s.altura_pessoas) for s in self.painel().evolucao}, {(0, 0)})


class DestaquesTests(PainelTestCase):
    """Nos últimos 7 dias do PainelTestCase, o mestre trouxe j1, j2 e j4 pela 1ª vez.

    Cada destaque começa pelo número, que o painel mostra grande."""

    def destaques(self, **extra):
        return [destaque.frase for destaque in self.painel(**extra).destaques]

    def quartas_cheias(self):
        """Mais três quartas às 19h com 4 pessoas (com a Tormenta, 16 em 4 semanas): 4 por quarta."""
        j = self.jogadores
        for d, quem in ((-8, j[0:3]), (-15, j[3:6]), (-22, j[6:9])):
            self.mesa(f'Quarta {d}', dia(d, 19), dia(d, 23), vieram=quem)

    def test_os_destaques_do_cenario(self):
        self.quartas_cheias()
        self.assertEqual(self.destaques(semanas=4), [
            '9 pessoas novas nas mesas de mestre.',
            '19h de quarta: o horário mais cheio.',
        ])

    def test_em_7_dias_sem_o_horario_mais_cheio(self):
        # Ele viria de outras 4 semanas, e nestes 7 dias o mais cheio pode ser outro (decisão de 2026-12-23).
        self.quartas_cheias()
        self.assertFalse(any('mais cheio' in frase for frase in self.destaques()))

    def test_numero_e_tom_de_cada_destaque(self):
        self.quartas_cheias()
        novas, horario = self.painel(semanas=4).destaques
        self.assertEqual((novas.numero, novas.tom), ('9', 'bom'))
        self.assertEqual((horario.numero, horario.tom), ('19h', 'neutro'))

    def test_nome_que_termina_em_ponto_nao_ganha_outro(self):
        self.mestre.first_name, self.mestre.last_name = 'Bruno', 'Almeida'
        self.mestre.save()
        self.assertEqual(self.destaques()[0], '3 pessoas novas nas mesas de Bruno A.')

    def test_fila_vem_primeiro_a_partir_de_3_pessoas(self):
        j = self.jogadores
        self.mesa('Catan lotado', dia(-5, 14), dia(-5, 17), vieram=[j[8]], espera=j[9:11], vagas=1, jogo=self.catan)
        self.assertFalse(any('de fora' in frase for frase in self.destaques()))  # 2 de fora: ainda não
        Inscricao.objects.create(mesa=Mesa.objects.get(titulo='Catan lotado'), usuario=j[11], status=Inscricao.Status.ESPERA)
        self.assertEqual(self.destaques()[0],
                         '3 pessoas ficaram de fora das mesas de Catan. Vale outro exemplar ou mais mesas.')
        fila = self.painel().destaques[0]
        self.assertEqual((fila.numero, fila.acao, fila.tom), ('3', 'Vale outro exemplar ou mais mesas.', 'atencao'))

    def test_fila_no_rpg_pede_mais_mesas(self):
        self.mesa('Tormenta lotada', dia(-5, 19), dia(-5, 23), vieram=[self.jogadores[8]],
                  espera=self.jogadores[9:12], vagas=1)
        self.assertEqual(self.destaques()[0], '3 pessoas ficaram de fora das mesas de Tormenta20. Vale abrir mais mesas.')

    def test_uma_pessoa_nova(self):
        Inscricao.objects.filter(mesa=self.tormenta).update(checkin_em=None)  # sobra a Ordem: só j4 é nova
        self.assertEqual(self.destaques()[0], '1 pessoa nova nas mesas de mestre.')

    def test_a_variacao_das_horas_fica_so_no_numero(self):
        # +88% (7h30 contra 4h): a seta do número já diz, e o destaque só repetia (decisão de 2026-12-23).
        self.assertEqual(self.painel().variacoes['horas'], Variacao(88))
        self.assertFalse(any('horas de mesa' in frase for frase in self.destaques()))

    def test_horario_mais_cheio_pelo_numero_do_mapa(self):
        quinta, sexta, terca, sabado = (3, 19), (4, 19), (1, 19), (5, 14)
        self.assertEqual(_mais_cheios({quinta: 6, sexta: 5, terca: 5}), ([3], 19))
        self.assertEqual(_mais_cheios({quinta: 6, sexta: 6, terca: 5}), ([3, 4], 19))  # empate: os dois dias
        self.assertEqual(_mais_cheios({quinta: 6, sabado: 6, terca: 5}), ([], None))   # em horários diferentes
        self.assertEqual(_mais_cheios({quinta: 6, sexta: 6}), ([], None))              # todos iguais
        self.assertEqual(_mais_cheios({quinta: 6}), ([], None))                        # um horário só
        self.assertEqual(_mais_cheios({}), ([], None))

    def test_mais_cheio_so_entre_os_de_costume(self):
        terca, quarta, quinta = (1, 19), (2, 19), (3, 19)
        medias = {terca: 4, quarta: 5, quinta: 3}
        self.assertEqual(_mais_cheios(medias, {terca, quinta}), ([1], 19))
        self.assertEqual(_mais_cheios(medias, {quinta}), ([3], 19))
        self.assertEqual(_mais_cheios(medias, set()), ([], None))

    def test_costume_e_mesa_em_mais_da_metade_das_semanas(self):
        def costume(*dias, semanas=4):
            Mesa.objects.all().delete()
            for d in dias:
                self.mesa(f'Mesa {d}', dia(d, 19), dia(d, 22), vieram=self.jogadores[:1])
            return _de_costume([_item(mesa) for mesa in Mesa.objects.all()], semanas)

        self.assertEqual(costume(-7, -14, -21), {(3, 19)})        # 3 de 4 quintas
        self.assertEqual(costume(-7, -14), set())                 # metade não basta
        self.assertEqual(costume(-7, -7, -7), set())              # 3 mesas na mesma noite são uma semana

    def test_dois_dias_empatados_no_mesmo_horario(self):
        self.quartas_cheias()
        j = self.jogadores
        for d, quem in ((-6, j[0:3]), (-13, j[3:6]), (-20, j[6:9]), (-27, j[9:11])):  # sextas: 15 pessoas, 3,75
            self.mesa(f'Sexta {d}', dia(d, 19), dia(d, 23), vieram=quem)
        self.assertIn('19h de quarta e sexta: os horários mais cheios.', self.destaques(semanas=4))

    def test_expansoes_a_partir_de_3_pessoas(self):
        j = self.jogadores
        for n, d in enumerate([-6, -5, -4]):  # j8, j9 e o mestre jogam Catan em 3 dias
            self.mesa(f'Catan {n}', dia(d, 9), dia(d, 12), vieram=j[8:10], jogo=self.catan)
        self.assertIn('3 pessoas jogaram Catan 3 vezes ou mais. Público para expansões.', self.destaques(semanas=4))

    def test_os_4_na_ordem_combinada(self):
        j = self.jogadores
        self.quartas_cheias()
        self.mesa('Catan lotado', dia(-5, 14), dia(-5, 17), vieram=[j[8]], espera=j[9:12], vagas=1, jogo=self.catan)
        for n, d in enumerate([-6, -4, -3]):  # com o Catan lotado, j8 e o mestre jogam Catan em 4 dias
            self.mesa(f'Catan {n}', dia(d, 9), dia(d, 12), vieram=j[7:9], jogo=self.catan)
        destaques = self.destaques(semanas=4)
        self.assertEqual(len(destaques), 4)
        self.assertIn('ficaram de fora', destaques[0])
        self.assertIn('pessoas novas nas mesas de', destaques[1])
        self.assertTrue(destaques[2].endswith('o horário mais cheio.'))
        self.assertEqual(destaques[3], '3 pessoas jogaram Catan 3 vezes ou mais. Público para expansões.')


class VariacaoTests(PainelTestCase):
    """As setas dos números grandes: em %, arredondadas, comparadas com o período anterior."""

    def test_contas_com_horas_reais_e_numeros(self):
        self.assertEqual(variacao(timedelta(hours=81), timedelta(hours=62)), Variacao(31))  # 30,6%
        self.assertEqual(variacao(Decimal('1660'), Decimal('1280')), Variacao(30))  # 29,7%
        caiu = variacao(7, 13)  # −46,2%
        self.assertEqual((caiu.percentual, caiu.caiu, caiu.subiu, caiu.tamanho), (-46, True, False, 46))
        igual = variacao(10, 10)
        self.assertEqual((igual.subiu, igual.caiu), (False, False))

    def test_sem_periodo_anterior_ou_com_ele_zerado(self):
        self.assertIsNone(variacao(5, None))
        self.assertIsNone(variacao(5, 0))
        self.assertIsNone(variacao(timedelta(hours=3), timedelta()))

    def test_variacoes_do_painel(self):
        variacoes = self.painel().variacoes
        # Últimos 7 dias: Tormenta e Ordem (7h30); 7 dias antes: a Antiga (4h).
        self.assertEqual(variacoes['horas'], Variacao(88))
        self.assertEqual(variacoes['realizadas'], Variacao(100))  # 2 contra 1
        self.antiga.delete()
        self.assertEqual(set(self.painel().variacoes.values()), {None})


class LojaNovaTests(PainelTestCase):
    """A primeira mesa da loja foi a Antiga, há 9 dias: ela usa o app há 2 semanas (decisão de 2026-12-23).

    As semanas de antes do app não são semanas vazias."""

    loja_nova = True

    def test_7_dias_comparam_a_partir_da_terceira_semana(self):
        # A 1ª semana pode ter começado no meio: sozinha, ela não serve de comparação.
        self.assertIsNone(self.painel().anteriores)
        self.assertEqual(set(self.painel().variacoes.values()), {None})
        self.mesa('Velha', dia(-16, 19), dia(-16, 23), vieram=[self.jogadores[0]])
        self.assertEqual(self.painel().variacoes['horas'], Variacao(88))

    def test_4_semanas_comparam_a_partir_da_oitava(self):
        self.mesa('Na 5ª semana', dia(-33, 19), dia(-33, 23), vieram=[self.jogadores[0]])
        self.assertIsNone(self.painel(semanas=4).anteriores)  # eram 3 semanas sem app: a seta diria +188%
        self.mesa('Na 8ª semana', dia(-50, 19), dia(-50, 23), vieram=[self.jogadores[0]])
        self.assertEqual(self.painel(semanas=4).variacoes['horas'], Variacao(44))  # 11h30 contra 8h
        self.assertIsNone(self.painel(semanas=12).anteriores)

    def test_a_media_do_mapa_conta_so_as_semanas_de_uso(self):
        painel = self.painel(semanas=4)
        self.assertEqual(painel.mapa.semanas, 2)
        self.assertEqual(celula(painel, 'Qua', '19h').pessoas, 2)  # a Tormenta: 4 pessoas em 2 semanas

    def test_sem_mesas_realizadas(self):
        Inscricao.objects.update(checkin_em=None)
        painel = self.painel(semanas=12)
        self.assertEqual((painel.mapa, painel.anteriores, painel.organizadores), (None, None, []))
