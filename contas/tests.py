"""Testes do comando garantir_admin (cria o admin pelas variáveis de ambiente)."""

import os
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase

VARIAVEIS = {
    'DJANGO_SUPERUSER_USERNAME': 'dono',
    'DJANGO_SUPERUSER_PASSWORD': 'mesa-de-rpg-quinta-19h',
    'DJANGO_SUPERUSER_EMAIL': 'dono@example.com',
}


def rodar(variaveis):
    # clear=True: o teste não depende das variáveis da máquina de quem roda.
    with mock.patch.dict(os.environ, variaveis, clear=True):
        call_command('garantir_admin', stdout=StringIO())


class GarantirAdminTests(TestCase):
    def test_cria_o_admin_pelas_variaveis(self):
        rodar(VARIAVEIS)
        admin = get_user_model().objects.get(username='dono')
        self.assertTrue(admin.is_superuser and admin.is_staff)
        self.assertTrue(admin.check_password('mesa-de-rpg-quinta-19h'))
        self.assertEqual(admin.email, 'dono@example.com')

    def test_sem_variaveis_nao_faz_nada(self):
        rodar({})
        self.assertFalse(get_user_model().objects.exists())

    def test_admin_existente_nao_tem_a_senha_trocada(self):
        get_user_model().objects.create_superuser('dono', 'dono@example.com', 'senha-trocada-no-admin')
        rodar(VARIAVEIS)
        self.assertTrue(get_user_model().objects.get(username='dono').check_password('senha-trocada-no-admin'))

    def test_senha_fraca_e_recusada(self):
        with self.assertRaisesMessage(CommandError, 'Senha do admin recusada'):
            rodar({**VARIAVEIS, 'DJANGO_SUPERUSER_PASSWORD': '12345678'})
        self.assertFalse(get_user_model().objects.exists())


class NomePublicoTests(SimpleTestCase):
    """Nas páginas públicas: primeiro nome + inicial do sobrenome (LGPD)."""

    def nome(self, first_name='', last_name='', username='usuario'):
        return get_user_model()(username=username, first_name=first_name, last_name=last_name).nome_publico

    def test_primeiro_nome_e_inicial(self):
        self.assertEqual(self.nome('Bruno', 'Almeida'), 'Bruno A.')
        self.assertEqual(self.nome('Bruno', 'almeida'), 'Bruno A.')

    def test_nome_composto_e_particula(self):
        self.assertEqual(self.nome('Ana Paula', 'da Silva'), 'Ana S.')
        self.assertEqual(self.nome('João', 'dos Santos e Souza'), 'João S.')

    def test_sem_sobrenome_ou_sem_nome(self):
        self.assertEqual(self.nome('Bruno'), 'Bruno')
        self.assertEqual(self.nome(username='dono'), 'dono')
