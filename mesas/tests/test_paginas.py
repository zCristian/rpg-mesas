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
