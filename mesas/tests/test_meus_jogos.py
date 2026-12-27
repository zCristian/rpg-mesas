"""Meus jogos: o histórico de quem está logado (services.jogos_da_pessoa)."""

from datetime import datetime, timedelta

from django.urls import reverse
from django.utils import timezone

from mesas.formatos import data_passada
from mesas.models import Inscricao, Mesa
from mesas.services import jogos_da_pessoa

from .base import FUSO, LojaTestCase, as_

DEPOIS = datetime(2026, 12, 20, 12, 0, tzinfo=FUSO)


class HistoricoTestCase(LojaTestCase):
    def setUp(self):
        self.ana, self.beto = self.jogadores[:2]

    def jogou(self, dias_antes, jogo=None, checkin=('ana',), organizador=None, **extra):
        """Uma mesa das 19h às 22h com Ana e Beto confirmados; `checkin` diz quem veio."""
        inicio = as_(19) - timedelta(days=dias_antes)
        mesa = self.criar_mesa(inicio, inicio + timedelta(hours=3), confirmados=2, jogo=jogo, organizador=organizador, **extra)
        quem = [{'ana': self.ana, 'beto': self.beto}[nome] for nome in checkin]
        mesa.inscricoes.filter(usuario__in=quem).update(checkin_em=inicio)
        return mesa


class JogosDaPessoaTests(HistoricoTestCase):
    def resumo(self, pessoa, agora=DEPOIS):
        return [(item.jogo.nome, item.vezes) for item in jogos_da_pessoa(pessoa, agora)]

    def test_do_mais_jogado_para_o_menos_com_a_ultima_mesa(self):
        self.jogou(1)
        antiga, recente = self.jogou(20, self.catan), self.jogou(5, self.catan)
        self.assertEqual(self.resumo(self.ana), [('Catan', 2), ('Tormenta20', 1)])
        self.assertEqual(jogos_da_pessoa(self.ana, DEPOIS)[0].mesas, (recente, antiga))

    def test_no_empate_o_mais_recente_vem_antes(self):
        self.jogou(1, self.catan)
        self.jogou(2)
        self.assertEqual(self.resumo(self.ana), [('Catan', 1), ('Tormenta20', 1)])

    def test_sem_check_in_nao_conta(self):
        self.jogou(1, checkin=['beto'])
        self.assertEqual(self.resumo(self.ana), [])

    def test_quem_organiza_conta_so_a_mesa_que_aconteceu(self):
        self.jogou(1, checkin=['ana', 'beto'])
        self.jogou(2, checkin=[])
        self.assertEqual(self.resumo(self.mestre), [('Tormenta20', 1)])  # dois check-ins, uma mesa

    def test_cancelada_em_andamento_e_na_fila_nao_contam(self):
        self.jogou(1, status=Mesa.Status.CANCELADA)
        mesa = self.jogou(0)
        self.assertEqual(self.resumo(self.ana, agora=as_(20)), [])
        self.assertEqual(self.resumo(self.ana, agora=as_(22)), [('Tormenta20', 1)])
        mesa.inscricoes.filter(usuario=self.ana).update(status=Inscricao.Status.ESPERA, checkin_em=None)
        self.assertEqual(self.resumo(self.ana), [])

    def test_uma_busca_so_com_qualquer_numero_de_mesas(self):
        for dia in range(1, 8):
            self.jogou(dia, self.catan if dia % 2 else None)
        with self.assertNumQueries(1):
            self.resumo(self.ana)


class PaginaTests(HistoricoTestCase):
    url = reverse('mesas:meus_jogos')

    def test_pede_login(self):
        self.assertRedirects(self.client.get(self.url), reverse('account_login') + '?next=/meus-jogos/', fetch_redirect_response=False)

    def test_mostra_as_vezes_e_so_o_que_e_da_pessoa(self):
        self.jogou(40, self.catan, titulo='Noite de Catan')
        self.jogou(33, self.catan)
        self.jogou(33, checkin=['beto'], titulo='Só do Beto')
        self.client.force_login(self.ana)
        resposta = self.client.get(self.url)
        self.assertContains(resposta, '1 jogo em 2 mesas. Só você vê.')
        ultima = data_passada(as_(19) - timedelta(days=33))
        self.assertContains(resposta, f'<strong>2 vezes</strong> · a última em {ultima}')
        self.assertContains(resposta, 'Noite de Catan')
        self.assertNotContains(resposta, 'Só do Beto')
        self.assertNotContains(resposta, 'Você organizou')

    def test_sem_historico_explica_o_que_falta(self):
        self.client.force_login(self.ana)
        self.assertContains(self.client.get(self.url), 'Nenhum jogo ainda.')

    def test_o_caminho_esta_no_perfil_e_em_minhas_mesas(self):
        self.jogou(40)
        self.client.force_login(self.ana)
        for pagina in ('contas:perfil', 'mesas:minhas_mesas'):
            with self.subTest(pagina):
                self.assertContains(self.client.get(reverse(pagina)), f'href="{self.url}">Meus jogos</a>')

    def test_a_data_diz_o_ano_so_quando_e_outro(self):
        hoje = timezone.localdate()
        self.assertEqual(data_passada(hoje), f'{hoje:%d/%m}')
        self.assertEqual(data_passada(hoje.replace(day=1, year=hoje.year - 1)), f'01/{hoje:%m}/{hoje.year - 1}')
