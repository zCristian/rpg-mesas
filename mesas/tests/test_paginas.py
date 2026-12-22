from django.test import TestCase
from django.urls import reverse


class HomeTests(TestCase):
    """Teste de fumaça: o site sobe e a página inicial responde.

    O foco dos testes do projeto são as regras de negócio (vagas, lista de
    espera, check-in) em services.py, não as telas.
    """

    def test_home_responde(self):
        resposta = self.client.get(reverse('mesas:home'))
        self.assertEqual(resposta.status_code, 200)
        self.assertTemplateUsed(resposta, 'base.html')


class LayoutBaseTests(TestCase):
    """O base.html prepara o que as telas do M3 em diante assumem."""

    def test_htmx_envia_o_token_csrf_em_toda_requisicao(self):
        # Sem isso, os POSTs do HTMX (entrar/sair da mesa) levam 403 do Django.
        resposta = self.client.get(reverse('mesas:home'))
        token = resposta.context['csrf_token']
        self.assertContains(resposta, f'hx-headers=\'{{"X-CSRFToken": "{token}"}}\'', html=False)

    def test_bibliotecas_da_cdn_tem_hash_de_integridade(self):
        resposta = self.client.get(reverse('mesas:home'))
        for arquivo in ('bootstrap@5.3.8/dist/css/bootstrap.min.css', 'htmx.org@2.0.11/dist/htmx.min.js'):
            with self.subTest(arquivo=arquivo):
                self.assertRegex(resposta.content.decode(), rf'{arquivo}"\s+integrity="sha384-')
