"""Testes do admin: as páginas abrem e os formulários aplicam a capacidade.

Os formulários usam o relógio de verdade (só o futuro conta na capacidade),
por isso as datas aqui são relativas a hoje, nunca fixas.
"""

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from mesas.admin import EventoLojaAdminForm, LojaAdminForm
from mesas.models import EventoLoja, Inscricao, Jogo, Loja, Mesa


def daqui_a(dias, hora):
    """Daqui a `dias` dias, na hora cheia dada (fuso da loja)."""
    return timezone.localtime().replace(hour=hora, minute=0, second=0, microsecond=0) + timedelta(days=dias)


class AdminTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.admin = User.objects.create_superuser('admin', 'admin@exemplo.com', 'senha')
        cls.jogador = User.objects.create(username='jogador')
        cls.loja = Loja.objects.create(
            nome='Dalaran', slug='dalaran', endereco='Rua', cidade='Joinville',
            lugares=12, modelo_cobranca=Loja.ModeloCobranca.HORA_MESA, preco_hora=Decimal('20.00'),
        )
        cls.jogo = Jogo.objects.create(nome='Tormenta20', slug='tormenta20', tipo=Jogo.Tipo.RPG)
        # Mesa daqui a uma semana, 19h–23h, ocupando 6 lugares (organizador + 5).
        cls.mesa = Mesa.objects.create(
            loja=cls.loja, jogo=cls.jogo, organizador=cls.admin, titulo='Tormenta',
            inicio=daqui_a(7, 19), fim=daqui_a(7, 23), vagas=5,
        )
        for i in range(5):
            usuario = cls.jogador if i == 0 else User.objects.create(username=f'jogador{i}')
            Inscricao.objects.create(mesa=cls.mesa, usuario=usuario, status=Inscricao.Status.CONFIRMADO)
        cls.evento = EventoLoja.objects.create(
            loja=cls.loja, titulo='Lançamento', inicio=daqui_a(8, 14), fim=daqui_a(8, 18), lugares=0,
        )


class PaginasDoAdminTests(AdminTestCase):
    def test_listas_e_formularios_abrem(self):
        self.client.force_login(self.admin)
        objetos = [self.loja, self.jogo, self.mesa, self.mesa.inscricoes.first(), self.evento]
        for objeto in objetos:
            info = (objeto._meta.app_label, objeto._meta.model_name)
            for url in [
                reverse('admin:%s_%s_changelist' % info),
                reverse('admin:%s_%s_changelist' % info) + '?q=a',  # busca
                reverse('admin:%s_%s_add' % info),
                reverse('admin:%s_%s_change' % info, args=[objeto.pk]),
            ]:
                with self.subTest(url=url):
                    self.assertEqual(self.client.get(url).status_code, 200)


class FormularioDaLojaTests(AdminTestCase):
    def dados(self, lugares):
        return {
            'nome': 'Dalaran', 'slug': 'dalaran', 'endereco': 'Rua', 'cidade': 'Joinville',
            'lugares': lugares, 'modelo_cobranca': 'hora_mesa', 'preco_hora': '20.00',
        }

    def test_reduzir_abaixo_da_ocupacao_e_recusado(self):
        form = LojaAdminForm(data=self.dados(5), instance=self.loja)
        self.assertFalse(form.is_valid())
        self.assertIn('Tormenta', form.errors['lugares'][0])

    def test_reduzir_ate_a_ocupacao_pode(self):
        self.assertTrue(LojaAdminForm(data=self.dados(6), instance=self.loja).is_valid())

    def test_aumentar_sempre_pode(self):
        self.assertTrue(LojaAdminForm(data=self.dados(30), instance=self.loja).is_valid())


class FormularioDoEventoTests(AdminTestCase):
    def dados(self, lugares, inicio=None, fim=None):
        return {
            'loja': self.loja.pk, 'titulo': 'Torneio', 'lugares': lugares,
            'inicio': inicio or daqui_a(7, 19), 'fim': fim or daqui_a(7, 22),
        }

    def test_evento_que_nao_cabe_e_recusado(self):
        form = EventoLojaAdminForm(data=self.dados(7))  # 6 da mesa + 7 = 13 > 12
        self.assertFalse(form.is_valid())
        self.assertIn('Tormenta', form.non_field_errors()[0])

    def test_evento_que_cabe(self):
        self.assertTrue(EventoLojaAdminForm(data=self.dados(6)).is_valid())  # 6 + 6 = 12

    def test_mais_lugares_que_a_loja_mostra_so_esse_erro(self):
        form = EventoLojaAdminForm(data=self.dados(13))
        self.assertFalse(form.is_valid())
        self.assertEqual(list(form.errors), ['lugares'])  # sem a mensagem de capacidade junto

    def test_editar_evento_existente(self):
        form = EventoLojaAdminForm(
            data=self.dados(12, inicio=daqui_a(8, 14), fim=daqui_a(8, 18)), instance=self.evento,
        )
        self.assertTrue(form.is_valid())
