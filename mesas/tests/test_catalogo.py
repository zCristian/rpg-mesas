"""Catálogo de componentes (/componentes/): quem vê, o que mostra, e que não mexe no banco."""

from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from mesas import catalogo
from mesas.models import Loja, Mesa

COMPONENTES = Path(settings.BASE_DIR, 'templates', 'cotton')


def nome_da_tag(arquivo):
    """templates/cotton/cartao/minha_mesa.html → "cartao.minha-mesa" (a tag é <c-cartao.minha-mesa>)."""
    return arquivo.relative_to(COMPONENTES).with_suffix('').as_posix().replace('/', '.').replace('_', '-')


class CatalogoTests(TestCase):
    url = reverse('mesas:componentes')

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.equipe_do_site = User.objects.create(username='admin', is_staff=True)
        cls.jogador = User.objects.create(username='jogador')

    def test_sem_ser_da_equipe_do_site_vai_para_o_login_do_admin(self):
        for pessoa in (None, self.jogador):
            with self.subTest(pessoa=pessoa):
                if pessoa:
                    self.client.force_login(pessoa)
                resposta = self.client.get(self.url)
                self.assertEqual(resposta.status_code, 302)
                self.assertTrue(resposta['Location'].startswith(reverse('admin:login')))

    def test_mostra_todos_os_componentes(self):
        self.client.force_login(self.equipe_do_site)
        resposta = self.client.get(self.url)
        self.assertEqual(resposta.status_code, 200)
        arquivos = sorted(COMPONENTES.rglob('*.html'))
        self.assertGreater(len(arquivos), 20)
        for arquivo in arquivos:
            with self.subTest(componente=nome_da_tag(arquivo)):
                self.assertContains(resposta, f'id="c-{nome_da_tag(arquivo)}"')

    def test_o_codigo_de_uso_aparece_escrito_e_nao_vira_componente(self):
        self.client.force_login(self.equipe_do_site)
        resposta = self.client.get(self.url)
        self.assertContains(resposta, '&lt;c-situacao :estado=&quot;estado&quot; /&gt;')
        self.assertContains(resposta, 'valor=&quot;{{ semana.horas|duracao }}&quot;')

    def test_os_exemplos_nao_usam_o_banco(self):
        with self.assertNumQueries(0):
            catalogo.exemplos()

    def test_o_filtro_de_exemplo_marca_a_opcao_escolhida(self):
        self.client.force_login(self.equipe_do_site)
        resposta = self.client.get(self.url, {'filtro': 'rpg'})
        self.assertContains(resposta, 'aria-current="page">RPG</a>')

    def test_os_botoes_de_exemplo_so_avisam(self):
        self.client.force_login(self.equipe_do_site)
        resposta = self.client.post(self.url, follow=True)
        self.assertRedirects(resposta, self.url)
        self.assertContains(resposta, 'O botão enviou. No catálogo, ele não muda nada.')
        # Pelo HTMX, a página inteira recarrega (HX-Redirect), como no cancelar da mesa.
        self.assertEqual(self.client.post(self.url, headers={'HX-Request': 'true'})['HX-Redirect'], self.url)
        self.assertEqual(Loja.objects.count() + Mesa.objects.count(), 0)
