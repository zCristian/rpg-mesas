"""Palavras impróprias (config/palavras.py): o que barra e, tão importante quanto, o que deixa passar."""

from django.test import SimpleTestCase

from config.palavras import tem_palavra_impropria
from mesas.forms import TITULO_MAXIMO
from mesas.management.commands import seed_demo


class PalavrasImpropriasTests(SimpleTestCase):
    def test_barra_a_palavra_o_plural_e_os_disfarces(self):
        for texto in (
            'Que merda', 'PORRA', 'Mesa das putas', 'Cuzão', 'm3rda', 'merdaaa', 'put@', 'm e r d a',
            'P.U.T.A', 'foda-se', 'Merda!', 'fuck this',
            'Estupro', 'Os estupradores', 'e5tupro',
        ):
            with self.subTest(texto):
                self.assertTrue(tem_palavra_impropria(texto))

    def test_deixa_passar_o_que_so_parece(self):
        for texto in (
            'A disputa pelo trono', 'O computador central', 'Vai Rolar', 'A curiosidade matou o gato',
            'Pica-pau amarelo', 'O veado branco', 'Cú Chulainn', 'Belinda Porras', 'João Pinto', 'D&D 5e', '2d6 + 3',
            '',
        ):
            with self.subTest(texto):
                self.assertFalse(tem_palavra_impropria(texto))

    def test_deixa_passar_o_vocabulario_de_rpg_e_os_avisos_de_conteudo(self):
        for texto in (
            'Matar o demônio', 'Sangue no inferno', 'O culto maldito', 'Caça aos nazistas', 'Assassinos da guilda',
            'Terror, sem cenas de sexo', 'Aviso: cita violência sexual',
        ):
            with self.subTest(texto):
                self.assertFalse(tem_palavra_impropria(texto))

    def test_a_demo_segue_as_regras_de_criar_mesa(self):
        for sessao in seed_demo.PROGRAMACAO:
            with self.subTest(sessao.titulo):
                self.assertLessEqual(len(sessao.titulo), TITULO_MAXIMO)
                self.assertFalse(tem_palavra_impropria(f'{sessao.titulo} {sessao.descricao}'))
        for _, nome, sobrenome in seed_demo.PESSOAS_DA_DEMO:
            with self.subTest(nome):
                self.assertFalse(tem_palavra_impropria(f'{nome} {sobrenome}'))
