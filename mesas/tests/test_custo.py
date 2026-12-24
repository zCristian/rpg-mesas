"""Testes de Mesa.custo_por_pessoa() (regra na nota "10 - Modelos de dados").

Usam SimpleTestCase e objetos não salvos: o cálculo só lê atributos da mesa e
da loja, sem consultar o banco, então os testes nem precisam criar um.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase

from mesas.models import Loja, Mesa

QUINTA_14H30 = datetime(2026, 12, 10, 14, 30, tzinfo=ZoneInfo('America/Sao_Paulo'))


def criar_mesa(duracao, vagas, modelo=Loja.ModeloCobranca.HORA_MESA,
               preco_hora=Decimal('20.00'), preco_entrada=None, confirmados=None):
    """Sem dizer os confirmados, a mesa está cheia."""
    loja = Loja(lugares=20, modelo_cobranca=modelo,
                preco_hora=preco_hora, preco_entrada=preco_entrada)
    mesa = Mesa(loja=loja, inicio=QUINTA_14H30, fim=QUINTA_14H30 + duracao, vagas=vagas)
    mesa.n_confirmados = vagas if confirmados is None else confirmados  # a contagem que a consulta traria
    return mesa


class CustoComQuemEstaNaMesaTests(SimpleTestCase):
    """O preço acompanha quem entra e quem sai (decisão de 2026-12-23).

    A Tormenta da demo: 3h × R$20 = R$60, com 4 vagas. Quem organiza também paga.
    """

    def tormenta(self, jogadores):
        return criar_mesa(timedelta(hours=3), vagas=4, confirmados=jogadores)

    def test_a_cada_jogador_que_entra_o_preco_cai(self):
        #         jogadores: (quem está de fora vê, quem está na mesa vê)
        esperado = {0: ('30.00', '60.00'),
                    1: ('20.00', '30.00'),
                    2: ('15.00', '20.00'),
                    3: ('12.00', '15.00'),
                    4: ('12.00', '12.00')}  # cheia: só entra no lugar de alguém, e a conta não muda
        for jogadores, (de_fora, na_mesa) in esperado.items():
            mesa = self.tormenta(jogadores)
            self.assertEqual(mesa.custo_por_pessoa(entrando=True), Decimal(de_fora), jogadores)
            self.assertEqual(mesa.custo_por_pessoa(), Decimal(na_mesa), jogadores)

    def test_quem_entra_paga_o_que_viu_de_fora(self):
        for jogadores in range(4):
            self.assertEqual(self.tormenta(jogadores).custo_por_pessoa(entrando=True),
                             self.tormenta(jogadores + 1).custo_por_pessoa())


class CustoPorHoraDeMesaTests(SimpleTestCase):
    def test_horas_inteiras_divide_entre_vagas_e_organizador(self):
        # O exemplo da nota 10: R$20 × 4h ÷ (4 vagas + organizador) = R$16
        mesa = criar_mesa(timedelta(hours=4), vagas=4)
        self.assertEqual(mesa.custo_por_pessoa(), Decimal('16.00'))

    def test_hora_iniciada_e_cobrada_inteira(self):
        # 3h30 → paga 4 horas
        mesa = criar_mesa(timedelta(hours=3, minutes=30), vagas=4)
        self.assertEqual(mesa.custo_por_pessoa(), Decimal('16.00'))

    def test_um_minuto_a_mais_ja_inicia_outra_hora(self):
        # 4h01 → paga 5 horas: R$20 × 5 ÷ 5 = R$20
        mesa = criar_mesa(timedelta(hours=4, minutes=1), vagas=4)
        self.assertEqual(mesa.custo_por_pessoa(), Decimal('20.00'))

    def test_proxima_hora_so_e_cobrada_depois_que_a_anterior_termina(self):
        # Começou 14:30: a 1ª hora vai até 15:30. Terminar exatamente às 15:30
        # paga 1 hora; às 15:31 a 2ª hora já começou e é paga inteira.
        ate_15h30 = criar_mesa(timedelta(hours=1), vagas=1)
        ate_15h31 = criar_mesa(timedelta(hours=1, minutes=1), vagas=1)
        self.assertEqual(ate_15h30.custo_por_pessoa(), Decimal('10.00'))  # R$20 × 1h ÷ 2
        self.assertEqual(ate_15h31.custo_por_pessoa(), Decimal('20.00'))  # R$20 × 2h ÷ 2

    def test_arredonda_para_baixo_na_terceira_casa_menor_que_5(self):
        # R$25 × 1h ÷ 3 = 8,333… → 8,33
        mesa = criar_mesa(timedelta(hours=1), vagas=2, preco_hora=Decimal('25.00'))
        self.assertEqual(mesa.custo_por_pessoa(), Decimal('8.33'))

    def test_arredonda_para_cima_na_terceira_casa_5_ou_mais(self):
        # R$20 × 4h ÷ 3 = 26,666… → 26,67 (ROUND_HALF_UP)
        mesa = criar_mesa(timedelta(hours=4), vagas=2)
        self.assertEqual(mesa.custo_por_pessoa(), Decimal('26.67'))

    def test_resultado_e_decimal_com_duas_casas(self):
        # assertEqual não basta: Decimal('16') == Decimal('16.00') é True.
        custo = criar_mesa(timedelta(hours=4), vagas=4).custo_por_pessoa()
        self.assertIsInstance(custo, Decimal)
        self.assertEqual(custo.as_tuple().exponent, -2)


class CustoOutrosModelosTests(SimpleTestCase):
    def test_entrada_cada_um_paga_a_sua(self):
        mesa = criar_mesa(timedelta(hours=4), vagas=4, modelo=Loja.ModeloCobranca.ENTRADA,
                          preco_hora=None, preco_entrada=Decimal('15.00'))
        self.assertEqual(mesa.custo_por_pessoa(), Decimal('15.00'))

    def test_consumo_nao_tem_valor_fixo(self):
        mesa = criar_mesa(timedelta(hours=4), vagas=4, modelo=Loja.ModeloCobranca.CONSUMO,
                          preco_hora=None)
        self.assertIsNone(mesa.custo_por_pessoa())


class HorasCobradasTests(SimpleTestCase):
    """A hora é paga assim que começa: 3h30 cobra 4h."""

    def test_horas_cobradas_sao_horas_iniciadas(self):
        self.assertEqual(criar_mesa(timedelta(hours=4), vagas=4).horas_cobradas, 4)
        self.assertEqual(criar_mesa(timedelta(hours=3, minutes=30), vagas=4).horas_cobradas, 4)
        self.assertEqual(criar_mesa(timedelta(hours=1, minutes=1), vagas=4).horas_cobradas, 2)
