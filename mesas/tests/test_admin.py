"""Testes do admin: as páginas abrem e os formulários aplicam a capacidade.

Os formulários usam o relógio de verdade (só o futuro conta na capacidade),
por isso as datas aqui são relativas a hoje, nunca fixas.
"""

from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from mesas import services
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


class RecriarAgendaDaDemoTests(TestCase):
    """Ação do admin que roda o seed_demo --recriar (decisão de 2026-12-22)."""

    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_superuser('admin', 'admin@exemplo.com', 'senha')

    def setUp(self):
        self.client.force_login(self.admin)

    def acao(self, *lojas):
        return self.client.post(reverse('admin:mesas_loja_changelist'), {
            'action': 'recriar_agenda_da_demo', '_selected_action': [loja.pk for loja in lojas],
        }, follow=True)

    def test_recria_a_agenda_com_datas_a_partir_de_hoje(self):
        call_command('seed_demo', stdout=StringIO())
        demo = Loja.objects.get(slug='dalaran')
        # Simula a agenda antiga: tudo empurrado um mês para trás.
        Mesa.objects.filter(loja=demo).update(inicio=timezone.now() - timedelta(days=30),
                                              fim=timezone.now() - timedelta(days=30) + timedelta(hours=4))
        resposta = self.acao(demo)
        self.assertContains(resposta, 'As mesas de exemplo foram refeitas')
        self.assertContains(resposta, 'Mesa da história')
        self.assertTrue(Mesa.objects.filter(loja=demo, inicio__gt=timezone.now()).exists())
        # A ficha da loja mostra o dia em que a agenda se renovou.
        self.assertContains(self.client.get(reverse('admin:mesas_loja_change', args=[demo.pk])), 'Demonstração renovada em')

    def test_recusa_loja_que_nao_e_a_demo(self):
        outra = Loja.objects.create(nome='Yona', slug='yona', endereco='Rua', cidade='Joinville',
                                    lugares=10, modelo_cobranca=Loja.ModeloCobranca.CONSUMO)
        resposta = self.acao(outra)
        self.assertContains(resposta, 'Selecione só a loja de demonstração')
        self.assertFalse(Mesa.objects.exists())


class PromocaoPeloAdminTests(AdminTestCase):
    """A equipe devolve lugares à loja no admin: a lista de espera sobe na hora (nota 10)."""

    def setUp(self):
        self.client.force_login(self.admin)
        # Loja com 12: a mesa da base ocupa 6. Torneio 4 + Catan (organizador + Ana) 2 = 12.
        self.torneio = EventoLoja.objects.create(
            loja=self.loja, titulo='Torneio', inicio=daqui_a(7, 18), fim=daqui_a(7, 22), lugares=4,
        )
        catan = Mesa.objects.create(
            loja=self.loja, jogo=self.jogo, organizador=get_user_model().objects.create(username='larissa'),
            titulo='Catan', inicio=daqui_a(7, 19), fim=daqui_a(7, 22), vagas=3,
        )
        User = get_user_model()
        services.entrar_na_mesa(catan, User.objects.create(username='ana'))
        self.beto = services.entrar_na_mesa(catan, User.objects.create(username='beto', first_name='Beto'))
        self.assertEqual(self.beto.status, Inscricao.Status.ESPERA)  # loja cheia

    def beto_entrou(self):
        self.beto.refresh_from_db()
        return self.beto.status == Inscricao.Status.CONFIRMADO

    def test_mais_lugares_na_loja(self):
        resposta = self.client.post(reverse('admin:mesas_loja_change', args=[self.loja.pk]), {
            'nome': 'Dalaran', 'slug': 'dalaran', 'endereco': 'Rua', 'cidade': 'Joinville',
            'lugares': 13, 'modelo_cobranca': 'hora_mesa', 'preco_hora': '20.00',
            'membros-TOTAL_FORMS': 0, 'membros-INITIAL_FORMS': 0,
            'membros-MIN_NUM_FORMS': 0, 'membros-MAX_NUM_FORMS': 1000,
            'horarios-TOTAL_FORMS': 0, 'horarios-INITIAL_FORMS': 0,
            'datas_diferentes-TOTAL_FORMS': 0, 'datas_diferentes-INITIAL_FORMS': 0,
        }, follow=True)
        self.assertTrue(self.beto_entrou())
        self.assertContains(resposta, 'Saíram da lista de espera e entraram na mesa: Beto (Catan)')

    def test_evento_com_menos_lugares(self):
        self.client.post(reverse('admin:mesas_eventoloja_change', args=[self.torneio.pk]), {
            'loja': self.loja.pk, 'titulo': 'Torneio', 'lugares': 3,
            'inicio_0': timezone.localtime(self.torneio.inicio).strftime('%d/%m/%Y'),
            'inicio_1': timezone.localtime(self.torneio.inicio).strftime('%H:%M:%S'),
            'fim_0': timezone.localtime(self.torneio.fim).strftime('%d/%m/%Y'),
            'fim_1': timezone.localtime(self.torneio.fim).strftime('%H:%M:%S'),
        })
        self.torneio.refresh_from_db()
        self.assertEqual(self.torneio.lugares, 3)
        self.assertTrue(self.beto_entrou())

    def test_evento_apagado(self):
        self.client.post(reverse('admin:mesas_eventoloja_delete', args=[self.torneio.pk]), {'post': 'yes'})
        self.assertFalse(EventoLoja.objects.filter(pk=self.torneio.pk).exists())
        self.assertTrue(self.beto_entrou())
