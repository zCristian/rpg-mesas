"""Testes da formatação (formatos.py).

Sem banco: objetos montados em memória, como em test_custo.py.
"""

from datetime import date, datetime, timedelta, timezone as tz
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase

from mesas import formatos
from mesas.models import Loja, Mesa

FUSO = ZoneInfo('America/Sao_Paulo')
R = 'R$\u00a0'  # "R$" + espaço que não quebra linha


def quinta(hora, minuto=0):
    """Quinta-feira, 24/12/2026."""
    return datetime(2026, 12, 24, hora, minuto, tzinfo=FUSO)


def mesa_da_historia(modelo=Loja.ModeloCobranca.HORA_MESA):
    loja = Loja(nome='Dalaran Games', cidade='Joinville', lugares=20, modelo_cobranca=modelo,
                preco_hora=Decimal('20.00'), preco_entrada=Decimal('15.00'))
    return Mesa(loja=loja, titulo='Tormenta20: one-shot para iniciantes',
                inicio=quinta(19), fim=quinta(23), vagas=4)


class HoraEDuracaoTests(SimpleTestCase):
    def test_hora_cheia_e_quebrada(self):
        self.assertEqual(formatos.hora(quinta(19)), '19h')
        self.assertEqual(formatos.hora(quinta(19, 30)), '19h30')
        self.assertEqual(formatos.hora(quinta(0, 5)), '0h05')

    def test_hora_vem_no_fuso_da_loja(self):
        # 22h em UTC = 19h em São Paulo.
        self.assertEqual(formatos.hora(datetime(2026, 12, 24, 22, 0, tzinfo=tz.utc)), '19h')

    def test_horario(self):
        self.assertEqual(formatos.horario(quinta(19), quinta(23)), '19h–23h')

    def test_duracao(self):
        self.assertEqual(formatos.duracao(timedelta(hours=4)), '4h')
        self.assertEqual(formatos.duracao(timedelta(hours=3, minutes=30)), '3h30')
        self.assertEqual(formatos.duracao(timedelta(hours=1, minutes=5)), '1h05')
        self.assertEqual(formatos.duracao(timedelta(minutes=45)), '45min')


class DiasTests(SimpleTestCase):
    HOJE = date(2026, 12, 22)  # terça

    def test_rotulo_do_dia(self):
        self.assertEqual(formatos.rotulo_do_dia(date(2026, 12, 22), self.HOJE), 'Hoje')
        self.assertEqual(formatos.rotulo_do_dia(date(2026, 12, 23), self.HOJE), 'Amanhã')
        self.assertEqual(formatos.rotulo_do_dia(date(2026, 12, 24), self.HOJE), 'Quinta, 24/12')
        self.assertEqual(formatos.rotulo_do_dia(date(2026, 12, 27), self.HOJE), 'Domingo, 27/12')

    def test_datetime_vira_o_dia_local(self):
        # 01h30 de sexta em UTC ainda é quinta, 22h30, em São Paulo.
        self.assertEqual(formatos.dia_e_data(datetime(2026, 12, 25, 1, 30, tzinfo=tz.utc)), 'Quinta, 24/12')

    def test_dia_curto(self):
        self.assertEqual(formatos.dia_curto(quinta(19)), 'Qui 24/12')
        self.assertEqual(formatos.dia_curto(date(2026, 12, 26)), 'Sáb 26/12')


class ReaisTests(SimpleTestCase):
    def test_redondo_sem_centavos_e_quebrado_com_centavos(self):
        self.assertEqual(formatos.reais(Decimal('16.00')), f'{R}16')
        self.assertEqual(formatos.reais(Decimal('26.666')), f'{R}26,67')
        self.assertEqual(formatos.reais(Decimal('8.333')), f'{R}8,33')

    def test_milhar_com_ponto(self):
        self.assertEqual(formatos.reais(Decimal('1234.5')), f'{R}1.234,50')
        self.assertEqual(formatos.reais(Decimal('1000')), f'{R}1.000')


class CustoResumidoTests(SimpleTestCase):
    def test_por_modelo_de_cobranca(self):
        self.assertEqual(formatos.custo_resumido(mesa_da_historia()), f'~{R}16 por pessoa')
        self.assertEqual(formatos.custo_resumido(mesa_da_historia(Loja.ModeloCobranca.ENTRADA)),
                         f'Entrada {R}15 por pessoa')
        self.assertEqual(formatos.custo_resumido(mesa_da_historia(Loja.ModeloCobranca.CONSUMO)),
                         'Só consumo no local')


class CobrancaDaLojaTests(SimpleTestCase):
    def test_por_modelo_de_cobranca(self):
        loja = mesa_da_historia().loja
        self.assertEqual(formatos.cobranca_da_loja(loja), f'Mesa a {R}20/h, dividido entre quem joga')
        loja.modelo_cobranca = Loja.ModeloCobranca.ENTRADA
        self.assertEqual(formatos.cobranca_da_loja(loja),
                         f'Entrada {R}15 por pessoa (vale o dia todo) + consumo')
        loja.modelo_cobranca = Loja.ModeloCobranca.CONSUMO
        self.assertEqual(formatos.cobranca_da_loja(loja), 'Sem taxa de mesa: só o consumo no local')
