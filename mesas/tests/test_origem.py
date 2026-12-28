"""Por onde a pessoa chegou à mesa: vale o último caminho antes de entrar (decisão de 2026-12-25)."""

from datetime import timedelta

from django.utils import timezone

from mesas.models import Inscricao

from .base import LojaTestCase

SITE = 'http://testserver'


class OrigemTests(LojaTestCase):
    def setUp(self):
        inicio = timezone.now() + timedelta(days=2)
        self.mesa = self.criar_mesa(inicio, inicio + timedelta(hours=3))
        self.url = self.mesa.get_absolute_url()
        self.ana = self.jogadores[0]

    def abrir(self, vindo_de=None, url=None):
        return self.client.get(url or self.url, headers={'Referer': vindo_de} if vindo_de else {}).context['origem']

    def entrar(self, origem):
        self.client.post(f'{self.url}entrar/', {'origem': origem})
        return Inscricao.objects.get(mesa=self.mesa, usuario=self.ana).origem

    def test_ana_abre_o_link_do_grupo(self):
        self.assertEqual(self.abrir(), 'link')
        self.assertEqual(self.abrir('https://web.whatsapp.com/'), 'link')

    def test_caio_acha_a_mesa_na_agenda(self):
        self.assertEqual(self.abrir(f'{SITE}/l/{self.loja.slug}/'), 'agenda')
        self.assertEqual(self.abrir(f'{SITE}/'), 'agenda')

    def test_do_login_do_perfil_e_da_propria_mesa_nao_da_para_saber(self):
        for caminho in ('/contas/login/', '/perfil/', self.url):
            self.assertEqual(self.abrir(SITE + caminho), '')

    def test_a_origem_atravessa_o_login(self):
        resposta = self.client.get(self.url, headers={'Referer': f'{SITE}/l/{self.loja.slug}/'})
        self.assertIn('%3Fde%3Dagenda', resposta.context['url_de_entrar'])
        self.assertEqual(self.abrir('https://accounts.google.com/', f'{self.url}?de=agenda'), 'agenda')
        self.assertEqual(self.abrir(url=f'{self.url}?de=inventado'), 'link')

    def test_o_botao_leva_a_origem_e_a_inscricao_guarda(self):
        self.client.force_login(self.ana)
        self.assertContains(self.client.get(self.url), '<input type="hidden" name="origem" value="link">', html=True)
        self.assertEqual(self.entrar('agenda'), 'agenda')

    def test_origem_inventada_fica_vazia(self):
        self.client.force_login(self.ana)
        self.assertEqual(self.entrar('outra'), '')

    def test_quem_sai_e_volta(self):
        self.client.force_login(self.ana)
        self.entrar('agenda')
        self.client.post(f'{self.url}sair/')
        self.assertEqual(self.entrar(''), 'agenda')  # sem saber, fica a de antes
        self.client.post(f'{self.url}sair/')
        self.assertEqual(self.entrar('link'), 'link')

    def test_quem_so_olha_nao_ganha_cookie_de_sessao(self):
        self.client.get(self.url)
        self.assertNotIn('sessionid', self.client.cookies)
