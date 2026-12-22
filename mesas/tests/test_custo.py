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
               preco_hora=Decimal('20.00'), preco_entrada=None):
    loja = Loja(lugares=20, modelo_cobranca=modelo,
                preco_hora=preco_hora, preco_entrada=preco_entrada)
    return Mesa(loja=loja, inicio=QUINTA_14H30, fim=QUINTA_14H30 + duracao, vagas=vagas)


class CustoPorHoraDeMesaTests(SimpleTestCase):
    def test_horas_inteiras_divide_entre_vagas_e_organizador(self):
        # O exemplo da demo: R$20 × 4h ÷ (4 vagas + organizador) = R$16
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


class CustoDaMesaTests(SimpleTestCase):
    """O total da mesa, que a página explica: "R$ 80 pela mesa (4h × R$ 20/h)"."""

    def test_horas_cobradas_sao_horas_iniciadas(self):
        self.assertEqual(criar_mesa(timedelta(hours=4), vagas=4).horas_cobradas, 4)
        self.assertEqual(criar_mesa(timedelta(hours=3, minutes=30), vagas=4).horas_cobradas, 4)
        self.assertEqual(criar_mesa(timedelta(hours=1, minutes=1), vagas=4).horas_cobradas, 2)

    def test_total_da_mesa_por_hora(self):
        self.assertEqual(criar_mesa(timedelta(hours=4), vagas=4).custo_da_mesa(), Decimal('80.00'))

    def test_sem_total_nos_outros_modelos(self):
        entrada = criar_mesa(timedelta(hours=4), vagas=4, modelo=Loja.ModeloCobranca.ENTRADA,
                             preco_hora=None, preco_entrada=Decimal('15.00'))
        consumo = criar_mesa(timedelta(hours=4), vagas=4, modelo=Loja.ModeloCobranca.CONSUMO, preco_hora=None)
        self.assertIsNone(entrada.custo_da_mesa())
        self.assertIsNone(consumo.custo_da_mesa())
