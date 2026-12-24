"""A versão no rodapé: diz qual site está aberto, o publicado ou o de teste."""

import os
from unittest import mock

from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from config.versao import VERSAO, versao_do_site

NO_RAILWAY = {'RAILWAY_PUBLIC_DOMAIN': 'exemplo.up.railway.app'}


class VersaoTests(SimpleTestCase):
    def test_publicado_mostra_o_commit(self):
        ambiente = NO_RAILWAY | {'RAILWAY_GIT_COMMIT_SHA': '5d46dde0123456789'}
        with mock.patch.dict(os.environ, ambiente, clear=True):
            self.assertEqual(versao_do_site(), {'numero': VERSAO, 'commit': '5d46dde'})

    def test_publicado_sem_o_commit_mostra_so_o_numero(self):
        with mock.patch.dict(os.environ, NO_RAILWAY, clear=True):
            self.assertEqual(versao_do_site(), {'numero': VERSAO, 'commit': ''})

    def test_fora_do_railway_diz_teste(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(versao_do_site(), {'numero': f'{VERSAO} · teste', 'commit': ''})


class RodapeTests(TestCase):
    def test_a_versao_aparece_no_rodape(self):
        self.assertContains(self.client.get(reverse('mesas:home')), f'Versão {VERSAO}')
