"""Testes da ocupação da loja e da validação de capacidade (services.py).

Regras na nota "10 - Modelos de dados": cada mesa aberta ocupa organizador +
confirmados; cada evento, os seus lugares; o pico nunca passa da loja.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.test import TestCase

from mesas.models import EventoLoja, Inscricao, Jogo, Loja, Mesa
from mesas.services import (
    CapacidadeExcedida,
    ocupacao_maxima,
    pico_de_ocupacao,
    validar_evento,
    validar_lugares_da_loja,
)

FUSO = ZoneInfo('America/Sao_Paulo')
ANTES = datetime(2026, 12, 1, 12, 0, tzinfo=FUSO)  # "agora" dos testes: antes de tudo


def as_(hora, minuto=0):
    """Quinta-feira, 10/12/2026, no horário dado."""
    return datetime(2026, 12, 10, hora, minuto, tzinfo=FUSO)


class OcupacaoTestCase(TestCase):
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

    def criar_mesa(self, inicio, fim, confirmados=0, espera=0, loja=None, **extra):
        """Mesa com `confirmados` jogadores confirmados (ocupa 1 + confirmados)."""
        mesa = Mesa.objects.create(
            loja=loja or self.loja, jogo=self.jogo, organizador=self.mestre,
            titulo=extra.pop('titulo', 'Mesa'), inicio=inicio, fim=fim, vagas=10, **extra,
        )
        pessoas = iter(self.jogadores)
        for _ in range(confirmados):
            Inscricao.objects.create(mesa=mesa, usuario=next(pessoas), status=Inscricao.Status.CONFIRMADO)
        for _ in range(espera):
            Inscricao.objects.create(mesa=mesa, usuario=next(pessoas), status=Inscricao.Status.ESPERA)
        return mesa

    def criar_evento(self, inicio, fim, lugares, titulo='Torneio'):
        return EventoLoja.objects.create(loja=self.loja, titulo=titulo, inicio=inicio, fim=fim, lugares=lugares)


class OcupacaoMaximaTests(OcupacaoTestCase):
    def test_loja_vazia(self):
        self.assertEqual(ocupacao_maxima(self.loja, as_(19), as_(23)), 0)

    def test_mesa_ocupa_organizador_mais_confirmados(self):
        self.criar_mesa(as_(19), as_(23), confirmados=3)
        self.assertEqual(ocupacao_maxima(self.loja, as_(19), as_(23)), 4)

    def test_espera_e_cancelados_nao_ocupam_lugar(self):
        mesa = self.criar_mesa(as_(19), as_(23), confirmados=2, espera=3)
        saiu = mesa.inscricoes.filter(status=Inscricao.Status.CONFIRMADO).first()
        saiu.status = Inscricao.Status.CANCELADO
        saiu.save()
        self.assertEqual(ocupacao_maxima(self.loja, as_(19), as_(23)), 2)  # organizador + 1

    def test_mesa_cancelada_nao_ocupa(self):
        self.criar_mesa(as_(19), as_(23), confirmados=5, status=Mesa.Status.CANCELADA)
        self.assertEqual(ocupacao_maxima(self.loja, as_(19), as_(23)), 0)

    def test_mesas_que_nao_se_encontram_nao_somam(self):
        # Exemplo da nota 10: A (19h–21h, 6) e B (21h–23h, 6) cruzam 20h–22h,
        # mas nunca acontecem juntas. O pico é 6, não 12.
        self.criar_mesa(as_(19), as_(21), confirmados=5)
        self.criar_mesa(as_(21), as_(23), confirmados=5)
        self.assertEqual(ocupacao_maxima(self.loja, as_(20), as_(22)), 6)

    def test_mesas_ao_mesmo_tempo_somam(self):
        self.criar_mesa(as_(19), as_(23), confirmados=5)  # 6
        self.criar_mesa(as_(20), as_(22), confirmados=3)  # 4, junto com a de cima
        self.assertEqual(ocupacao_maxima(self.loja, as_(18), as_(23)), 10)

    def test_mesa_que_comecou_antes_conta_desde_o_inicio_do_intervalo(self):
        self.criar_mesa(as_(18), as_(22), confirmados=2)
        self.assertEqual(ocupacao_maxima(self.loja, as_(20), as_(21)), 3)

    def test_intervalo_semiaberto_quem_acaba_quando_outro_comeca_nao_conta(self):
        self.criar_mesa(as_(15), as_(19), confirmados=5)
        self.assertEqual(ocupacao_maxima(self.loja, as_(19), as_(23)), 0)

    def test_evento_ocupa_os_seus_lugares(self):
        self.criar_evento(as_(19), as_(22), lugares=8)
        self.criar_mesa(as_(20), as_(23), confirmados=2)
        self.assertEqual(ocupacao_maxima(self.loja, as_(19), as_(23)), 11)

    def test_evento_informativo_nao_ocupa(self):
        self.criar_evento(as_(19), as_(22), lugares=0)
        self.assertEqual(ocupacao_maxima(self.loja, as_(19), as_(23)), 0)

    def test_outra_loja_nao_conta(self):
        outra = Loja.objects.create(nome='Yona', slug='yona', endereco='Rua', cidade='Joinville',
                                    lugares=10, modelo_cobranca=Loja.ModeloCobranca.CONSUMO)
        self.criar_mesa(as_(19), as_(23), confirmados=5, loja=outra)
        self.assertEqual(ocupacao_maxima(self.loja, as_(19), as_(23)), 0)

    def test_sem_fim_olha_tudo_daqui_para_a_frente(self):
        self.criar_mesa(as_(19), as_(23), confirmados=3)
        self.criar_mesa(as_(19) + timedelta(days=7), as_(23) + timedelta(days=7), confirmados=7)
        self.assertEqual(ocupacao_maxima(self.loja, ANTES), 8)

    def test_pico_informa_quando_e_quem_ocupa(self):
        self.criar_mesa(as_(19), as_(21), confirmados=1, titulo='Cedo')
        tarde = self.criar_mesa(as_(20), as_(23), confirmados=4, titulo='Tarde')
        pico = pico_de_ocupacao(self.loja, as_(18), as_(23))
        self.assertEqual((pico.lugares, pico.instante), (7, as_(20)))
        self.assertIn(tarde, [o.objeto for o in pico.ocupantes])


class ValidarEventoTests(OcupacaoTestCase):
    def test_evento_que_cabe(self):
        self.criar_mesa(as_(19), as_(23), confirmados=3)  # 4 de 12
        validar_evento(self.loja, as_(19), as_(22), lugares=8, agora=ANTES)  # 4 + 8 = 12: cabe

    def test_evento_que_nao_cabe_lista_as_mesas(self):
        self.criar_mesa(as_(19), as_(23), confirmados=3, titulo='Tormenta')  # 4 de 12
        with self.assertRaises(CapacidadeExcedida) as erro:
            validar_evento(self.loja, as_(19), as_(22), lugares=9, agora=ANTES)
        self.assertIn('Tormenta', erro.exception.message)
        self.assertIn('4 de 12', erro.exception.message)

    def test_editar_evento_nao_conta_ele_mesmo_duas_vezes(self):
        evento = self.criar_evento(as_(19), as_(22), lugares=10)
        validar_evento(self.loja, as_(19), as_(22), lugares=12, evento=evento, agora=ANTES)

    def test_evento_informativo_sempre_cabe(self):
        self.criar_mesa(as_(19), as_(23), confirmados=10)  # loja cheia (11 de 12)
        validar_evento(self.loja, as_(19), as_(22), lugares=0, agora=ANTES)

    def test_parte_que_ja_passou_nao_conta(self):
        self.criar_mesa(as_(15), as_(18), confirmados=10)  # já acabou quando "agora" = 19h
        validar_evento(self.loja, as_(15), as_(22), lugares=12, agora=as_(19))


class ValidarLugaresDaLojaTests(OcupacaoTestCase):
    def test_reduzir_ate_a_ocupacao_do_pico_pode(self):
        self.criar_mesa(as_(19), as_(23), confirmados=5)  # 6
        validar_lugares_da_loja(self.loja, 6, agora=ANTES)

    def test_reduzir_abaixo_da_ocupacao_nao_pode(self):
        self.criar_mesa(as_(19), as_(23), confirmados=5, titulo='Tormenta')
        with self.assertRaises(CapacidadeExcedida) as erro:
            validar_lugares_da_loja(self.loja, 5, agora=ANTES)
        self.assertIn('Tormenta', erro.exception.message)

    def test_mesas_que_ja_acabaram_nao_impedem(self):
        self.criar_mesa(as_(19), as_(23), confirmados=10)
        validar_lugares_da_loja(self.loja, 1, agora=as_(23))
