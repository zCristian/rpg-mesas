"""Os lugares em hexágonos (templatetags/lugares.py), com os exemplos combinados."""

from django.test import SimpleTestCase

from mesas.models import Mesa
from mesas.services import EstadoDaMesa, Situacao
from mesas.templatetags.lugares import assentos, bloco, colunas, em_pecas, lugares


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

    def test_vazio_quando_nao_aceita_mais_inscricao(self):
        for situacao in (Situacao.ANDAMENTO, Situacao.ENCERRADA, Situacao.CANCELADA):
            with self.subTest(situacao):
                self.assertEqual(lugares(mesa(4, 2), EstadoDaMesa(situacao, 0, 0)), [])

    def test_vazio_acima_de_10_lugares(self):
        self.assertEqual(len(lugares(mesa(10, 3), EstadoDaMesa(Situacao.VAGAS, 7, 0))), 10)
        self.assertEqual(lugares(mesa(11, 3), EstadoDaMesa(Situacao.VAGAS, 8, 0)), [])


class AssentosTests(SimpleTestCase):
    """Os da página da mesa, com quem está em cada lugar."""

    def test_cada_pessoa_no_seu_lugar_e_o_resto_vazio(self):
        self.assertEqual(assentos(mesa(4, 2), EstadoDaMesa(Situacao.VAGAS, 1, 0), ['Ana', 'Caio']),
                         [('ocupado', 'Ana'), ('ocupado', 'Caio'), ('livre', None), ('fechado', None)])

    def test_depois_que_comeca_so_quem_tinha_lugar(self):
        for situacao in (Situacao.ANDAMENTO, Situacao.ENCERRADA):
            with self.subTest(situacao):
                self.assertEqual(assentos(mesa(4, 1), EstadoDaMesa(situacao, 0, 0), ['Ana']), [('ocupado', 'Ana')])

    def test_acima_de_10_lugares_nao_ha_pecas(self):
        self.assertEqual(assentos(mesa(12, 1), EstadoDaMesa(Situacao.VAGAS, 11, 0), ['Ana']), [])

    def test_ate_5_numa_linha_e_mais_que_isso_em_duas_parelhas(self):
        self.assertEqual([colunas(n) for n in range(1, 11)], [1, 2, 3, 4, 5, 3, 4, 4, 5, 5])


class ChegadasTests(SimpleTestCase):
    """Quem já chegou, na tela do QR: no computador, as peças ficam num bloco ao lado do código."""

    def test_o_bloco_e_quase_quadrado(self):
        self.assertEqual([bloco(n) for n in range(1, 11)], [1, 2, 2, 2, 3, 3, 3, 3, 3, 4])

    def test_acima_de_10_pessoas_nao_ha_pecas(self):
        self.assertTrue(em_pecas(['Ana'] * 10))
        self.assertFalse(em_pecas(['Ana'] * 11))
