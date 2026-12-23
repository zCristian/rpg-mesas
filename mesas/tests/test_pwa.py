"""O site como aplicativo no celular: manifesto, ícones, service worker e a tela sem internet."""

import struct
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase
from django.urls import reverse


class ManifestoTests(TestCase):
    def setUp(self):
        self.resposta = self.client.get('/manifest.webmanifest')
        self.manifesto = self.resposta.json()

    def test_abre_na_pagina_inicial_sem_a_barra_do_navegador(self):
        self.assertEqual(self.resposta['Content-Type'], 'application/manifest+json')
        self.assertEqual(self.manifesto['start_url'], reverse('mesas:home'))
        self.assertEqual(self.manifesto['display'], 'standalone')

    def test_os_icones_existem_no_tamanho_que_dizem(self):
        for icone in self.manifesto['icons']:
            with self.subTest(icone['src']):
                arquivo = finders.find(icone['src'].removeprefix(settings.STATIC_URL))
                self.assertIsNotNone(arquivo)
                largura, altura = struct.unpack('>II', Path(arquivo).read_bytes()[16:24])  # o cabeçalho do PNG
                self.assertEqual(f'{largura}x{altura}', icone['sizes'])

    def test_as_cores_sao_as_do_site(self):
        tokens = Path(finders.find('css/base/tokens.css')).read_text()
        self.assertIn(f"--rm-papel: {self.manifesto['background_color']};", tokens)

    def test_toda_pagina_aponta_para_o_manifesto(self):
        resposta = self.client.get(reverse('mesas:home'))
        self.assertContains(resposta, '<link rel="manifest" href="/manifest.webmanifest">')
        self.assertContains(resposta, 'rel="apple-touch-icon"')
        self.assertContains(resposta, 'js/pwa.js')


class InstalarTests(TestCase):
    """O botão "Adicionar à tela inicial". Quando ele aparece é o pwa.js que decide, no navegador."""

    def test_fica_na_pagina_inicial_e_no_perfil_escondido_ate_dar_para_instalar(self):
        self.client.force_login(get_user_model().objects.create(username='ana', first_name='Ana'))
        for pagina in ('mesas:home', 'contas:perfil'):
            with self.subTest(pagina):
                resposta = self.client.get(reverse(pagina))
                self.assertContains(resposta, '<div class="instalar" data-instalar hidden>', count=1)
                self.assertContains(resposta, 'Adicionar à tela inicial')
                for navegador in ('iphone', 'firefox'):  # os que não instalam pelo botão
                    self.assertContains(resposta, f'data-passos="{navegador}" hidden>', count=1)

    def test_nao_aparece_no_meio_de_uma_tarefa(self):
        self.assertNotContains(self.client.get(reverse('contas:termos')), 'data-instalar')


class SemInternetTests(SimpleTestCase):
    def test_o_service_worker_fica_na_raiz_e_nao_envelhece(self):
        # Na raiz, ele cuida do site todo; e o endereço está escrito no static/js/pwa.js.
        self.assertEqual(reverse('service_worker'), '/sw.js')
        self.assertIn("register('/sw.js')", Path(finders.find('js/pwa.js')).read_text())
        resposta = self.client.get('/sw.js')
        self.assertEqual(resposta['Content-Type'], 'text/javascript; charset=utf-8')
        self.assertEqual(resposta['Cache-Control'], 'no-cache')

    def test_ele_leva_a_tela_e_nao_guarda_paginas(self):
        # Uma agenda guardada mostraria vaga que já foi ocupada (decisão de 2026-12-23).
        self.assertContains(self.client.get('/sw.js'), 'sem internet')
        self.assertNotContains(self.client.get('/sw.js'), 'caches')

    def test_a_tela_nao_depende_da_rede(self):
        tela = render_to_string('pwa/sem_internet.html')
        self.assertIn('Você está sem internet', tela)
        self.assertIn('Tentar de novo', tela)
        for pedido in ('/static/', 'http', 'src=', '<link'):
            self.assertNotIn(pedido, tela)
