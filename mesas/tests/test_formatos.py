"""Testes da formatação (formatos.py) e dos textos de compartilhar (compartilhar.py).

Sem banco: objetos montados em memória, como em test_custo.py.
"""

from datetime import date, datetime, timedelta, timezone as tz
from decimal import Decimal
from urllib.parse import unquote
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase

from mesas import compartilhar, formatos
from mesas.models import Jogo, Loja, Mesa
from mesas.services import EstadoDaMesa, Situacao

FUSO = ZoneInfo('America/Sao_Paulo')
R = 'R$\u00a0'  # "R$" + espaço que não quebra linha


def quinta(hora, minuto=0):
    """Quinta-feira, 24/12/2026."""
    return datetime(2026, 12, 24, hora, minuto, tzinfo=FUSO)


def mesa_da_historia(modelo=Loja.ModeloCobranca.HORA_MESA, confirmados=2):
    """4 vagas e R$ 80 pela mesa: com 2 confirmados, quem entrar paga 80 ÷ 4 = R$ 20."""
    loja = Loja(nome='Dalaran Games', cidade='Joinville', lugares=20, modelo_cobranca=modelo,
                preco_hora=Decimal('20.00'), preco_entrada=Decimal('15.00'))
    mesa = Mesa(loja=loja, jogo=Jogo(nome='Tormenta20'), titulo='A torre do mago',
                inicio=quinta(19), fim=quinta(23), vagas=4)
    mesa.n_confirmados = confirmados
    return mesa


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
        self.assertEqual(formatos.duracao(timedelta()), '0h')  # período sem mesas, no painel
        self.assertEqual(formatos.duracao(timedelta(hours=26, minutes=30)), '26h30')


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

    def test_dia_e_mes(self):
        self.assertEqual(formatos.dia_e_mes(date(2026, 11, 5)), '05/11')
        self.assertEqual(formatos.dia_e_mes(datetime(2026, 12, 25, 1, 30, tzinfo=tz.utc)), '24/12')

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

    def test_numero_sem_o_simbolo_para_o_preco_do_cartao(self):
        self.assertEqual(formatos.numero_em_reais(Decimal('16.00')), '16')
        self.assertEqual(formatos.numero_em_reais(Decimal('13.333')), '13,33')


class CustoResumidoTests(SimpleTestCase):
    def test_por_modelo_de_cobranca(self):
        self.assertEqual(formatos.custo_resumido(mesa_da_historia()), f'{R}20 por pessoa')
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


class TituloComJogoTests(SimpleTestCase):
    def test_diz_o_jogo_sem_repetir(self):
        for jogo, variados, titulo, esperado in (
            ('Tormenta20', False, 'A torre do mago', 'Tormenta20: A torre do mago'),
            ('Catan', False, 'Catan para quem já joga', 'Catan para quem já joga'),
            ('Dixit', False, 'dixit', 'dixit'),
            ('Jogos de tabuleiro variados', True, 'Tarde na loja', 'Tarde na loja'),
        ):
            with self.subTest(titulo):
                self.assertEqual(Mesa(jogo=Jogo(nome=jogo, variados=variados), titulo=titulo).titulo_com_jogo, esperado)


class CompartilharTests(SimpleTestCase):
    URL = 'https://rpg-mesas-production.up.railway.app/m/12/'

    def test_texto_da_mesa_e_o_exemplo_aprovado(self):
        texto = compartilhar.texto_da_mesa(mesa_da_historia(), EstadoDaMesa(Situacao.VAGAS, 2, 0), self.URL)
        self.assertEqual(texto, '\n'.join([
            'Bora jogar? *Tormenta20: A torre do mago*',
            'Quinta, 24/12, das 19h às 23h, na Dalaran Games',
            f'2 vagas · {R}20 por pessoa',
            self.URL,
        ]))

    def test_texto_da_mesa_lotada(self):
        texto = compartilhar.texto_da_mesa(mesa_da_historia(confirmados=4), EstadoDaMesa(Situacao.LOTADA, 0, 2), self.URL)
        self.assertIn(f'Mesa lotada · entre na lista de espera · {R}16 por pessoa', texto)

    def test_link_do_whatsapp_leva_o_texto_inteiro(self):
        texto = 'Bora jogar? *Tormenta*\nQuinta & cia\nhttps://x.com/m/1/'
        link = compartilhar.link_whatsapp(texto)
        self.assertTrue(link.startswith('https://wa.me/?text='))
        self.assertNotIn(' ', link)
        self.assertEqual(unquote(link.removeprefix('https://wa.me/?text=')), texto)

    def test_previa_da_mesa(self):
        self.assertEqual(
            compartilhar.previa_da_mesa(mesa_da_historia(), EstadoDaMesa(Situacao.VAGAS, 2, 0)),
            f'Qui 24/12 · 19h–23h · Dalaran Games · 2 vagas · {R}20 por pessoa',
        )
        self.assertEqual(
            compartilhar.previa_da_mesa(mesa_da_historia(), EstadoDaMesa(Situacao.CANCELADA, 0, 0)),
            'Qui 24/12 · 19h–23h · Dalaran Games · Cancelada',
        )

    def test_previa_da_loja(self):
        loja = mesa_da_historia().loja
        self.assertTrue(compartilhar.previa_da_loja(loja, 7).startswith('7 mesas de RPG e tabuleiro'))
        self.assertTrue(compartilhar.previa_da_loja(loja, 1).startswith('1 mesa de RPG'))
        self.assertEqual(compartilhar.previa_da_loja(loja, 0),
                         'Agenda de mesas de RPG e jogos de tabuleiro em Joinville.')
