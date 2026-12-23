"""As bolinhas dos lugares (templatetags/lugares.py), com os exemplos combinados."""

from django.test import SimpleTestCase

from mesas.models import Mesa
from mesas.services import EstadoDaMesa, Situacao
from mesas.templatetags.lugares import lugares


def mesa(vagas, confirmados):
    m = Mesa(vagas=vagas)
    m.n_confirmados = confirmados  # como a agenda traz (com_contagens)
    return m


class LugaresTests(SimpleTestCase):
    def test_cheias_para_quem_entrou_vazias_para_as_vagas(self):
        self.assertEqual(lugares(mesa(4, 2), EstadoDaMesa(Situacao.VAGAS, 2, 0)),
                         ['ocupado', 'ocupado', 'livre', 'livre'])

    def test_loja_cheia_apaga_o_lugar_que_nao_da_para_pegar(self):
        # 4 lugares, 2 confirmados, mas a loja só tem 1 lugar livre no horário.
        self.assertEqual(lugares(mesa(4, 2), EstadoDaMesa(Situacao.VAGAS, 1, 0)),
                         ['ocupado', 'ocupado', 'livre', 'fechado'])
        self.assertEqual(lugares(mesa(4, 2), EstadoDaMesa(Situacao.LOJA_CHEIA, 0, 0)),
                         ['ocupado', 'ocupado', 'fechado', 'fechado'])

    def test_mesa_lotada_fica_toda_cheia(self):
        self.assertEqual(lugares(mesa(4, 4), EstadoDaMesa(Situacao.LOTADA, 0, 3)), ['ocupado'] * 4)

    def test_sem_bolinhas_quando_nao_aceita_mais_inscricao(self):
        for situacao in (Situacao.ANDAMENTO, Situacao.ENCERRADA, Situacao.CANCELADA):
            with self.subTest(situacao):
                self.assertEqual(lugares(mesa(4, 2), EstadoDaMesa(situacao, 0, 0)), [])

    def test_sem_bolinhas_acima_de_10_lugares(self):
        self.assertEqual(len(lugares(mesa(10, 3), EstadoDaMesa(Situacao.VAGAS, 7, 0))), 10)
        self.assertEqual(lugares(mesa(11, 3), EstadoDaMesa(Situacao.VAGAS, 8, 0)), [])
