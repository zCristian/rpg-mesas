"""Testes das páginas públicas (M2): respondem, mostram o essencial e respeitam as decisões.

O foco dos testes do projeto são as regras de negócio (test_agenda.py,
test_ocupacao.py...); aqui fica o que só existe na tela: o pedaço do HTMX, a
prévia do link, o aviso de demonstração e os nomes públicos.
"""

from datetime import timedelta
from decimal import Decimal
from urllib.parse import unquote

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from mesas.models import Inscricao, Jogo, Loja, Mesa

HTMX = {'HX-Request': 'true'}


def amanha_as(hora):
    amanha = timezone.localtime() + timedelta(days=1)
    return amanha.replace(hour=hora, minute=0, second=0, microsecond=0)


class PaginasTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.mestre = User.objects.create(username='bruno.almeida', first_name='Bruno', last_name='Almeida')
        jogadores = [User.objects.create(username=f'j{i}', first_name=nome, last_name='Silva')
                     for i, nome in enumerate(['Ana', 'João'])]
        cls.loja = Loja.objects.create(
            nome='Dalaran Games', slug='dalaran', endereco='Rua', cidade='Joinville', lugares=20,
            modelo_cobranca=Loja.ModeloCobranca.HORA_MESA, preco_hora=Decimal('20.00'), demonstracao=True,
        )
        cls.tormenta = Jogo.objects.create(nome='Tormenta20', slug='tormenta20', tipo=Jogo.Tipo.RPG)
        cls.catan = Jogo.objects.create(nome='Catan', slug='catan', tipo=Jogo.Tipo.TABULEIRO)
        cls.mesa = Mesa.objects.create(
            loja=cls.loja, jogo=cls.tormenta, organizador=cls.mestre, vagas=4,
            titulo='Tormenta20: one-shot para iniciantes', inicio=amanha_as(19), fim=amanha_as(23),
        )
        for jogador in jogadores:
            Inscricao.objects.create(mesa=cls.mesa, usuario=jogador, status=Inscricao.Status.CONFIRMADO)
        cls.mesa_catan = Mesa.objects.create(
            loja=cls.loja, jogo=cls.catan, organizador=cls.mestre, vagas=3,
            titulo='Catan com regras explicadas', inicio=amanha_as(19), fim=amanha_as(22),
        )

    def url_loja(self, **params):
        url = reverse('mesas:loja', kwargs={'slug': 'dalaran'})
        return url + ('?' + '&'.join(f'{k}={v}' for k, v in params.items()) if params else '')


class HomeTests(PaginasTestCase):
    def test_lista_as_lojas_com_selo_de_demonstracao(self):
        resposta = self.client.get(reverse('mesas:home'))
        self.assertEqual(resposta.status_code, 200)
        self.assertTemplateUsed(resposta, 'base.html')
        self.assertContains(resposta, self.loja.get_absolute_url())
        self.assertContains(resposta, 'Demonstração')
        self.assertContains(resposta, '2 mesas marcadas')


class LayoutBaseTests(PaginasTestCase):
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


class PaginaDaLojaTests(PaginasTestCase):
    def test_agenda_mostra_a_mesa_da_historia(self):
        resposta = self.client.get(self.url_loja())
        self.assertTemplateUsed(resposta, 'mesas/loja.html')
        self.assertContains(resposta, 'Tormenta20: one-shot para iniciantes')
        self.assertContains(resposta, '2 vagas')
        self.assertContains(resposta, '<span class="canhoto-valor">16</span>', html=True)  # ~R$ 16 no canhoto
        self.assertContains(resposta, 'Amanhã')

    def test_mesa_lotada_mostra_a_lista_de_espera(self):
        User = get_user_model()
        for i in range(4):  # Catan: 3 vagas, então a 4ª pessoa vai para a espera
            Inscricao.objects.create(
                mesa=self.mesa_catan, usuario=User.objects.create(username=f'catan{i}'),
                status=Inscricao.Status.CONFIRMADO if i < 3 else Inscricao.Status.ESPERA,
            )
        resposta = self.client.get(self.url_loja())
        self.assertContains(resposta, '<span class="situacao situacao-fila">Lista de espera</span>', html=True)
        self.assertContains(resposta, 'Mesa lotada, 1 na fila')

    def test_ultima_vaga(self):
        Inscricao.objects.create(mesa=self.mesa_catan, usuario=get_user_model().objects.create(username='a'),
                                 status=Inscricao.Status.CONFIRMADO)
        Inscricao.objects.create(mesa=self.mesa_catan, usuario=get_user_model().objects.create(username='b'),
                                 status=Inscricao.Status.CONFIRMADO)
        self.assertContains(self.client.get(self.url_loja()), 'Última vaga')

    def test_loja_inexistente_da_404(self):
        self.assertEqual(self.client.get(reverse('mesas:loja', kwargs={'slug': 'nao-existe'})).status_code, 404)

    def test_filtro_por_tipo(self):
        resposta = self.client.get(self.url_loja(tipo='tabuleiro'))
        self.assertContains(resposta, 'Catan com regras explicadas')
        self.assertNotContains(resposta, 'Tormenta20: one-shot')

    def test_tipo_invalido_mostra_tudo(self):
        resposta = self.client.get(self.url_loja(tipo='xadrez'))
        self.assertContains(resposta, 'Catan com regras explicadas')
        self.assertContains(resposta, 'Tormenta20: one-shot')

    def test_pedido_do_htmx_recebe_so_a_agenda(self):
        resposta = self.client.get(self.url_loja(tipo='rpg'), headers=HTMX)
        self.assertTemplateUsed(resposta, 'mesas/_agenda.html')
        self.assertTemplateNotUsed(resposta, 'base.html')
        self.assertContains(resposta, 'id="agenda"')
        self.assertNotContains(resposta, '<html')

    def test_voltar_no_navegador_sem_cache_recebe_a_pagina_inteira(self):
        resposta = self.client.get(self.url_loja(), headers={**HTMX, 'HX-History-Restore-Request': 'true'})
        self.assertTemplateUsed(resposta, 'base.html')

    def test_cache_do_navegador_separa_pagina_e_pedaco(self):
        self.assertIn('HX-Request', self.client.get(self.url_loja())['Vary'])

    def test_aviso_de_demonstracao_e_fora_do_google(self):
        resposta = self.client.get(self.url_loja())
        self.assertContains(resposta, 'loja e mesas fictícias')
        self.assertContains(resposta, '<meta name="robots" content="noindex">', html=True)

    def test_loja_real_sem_aviso_e_indexavel(self):
        Loja.objects.filter(pk=self.loja.pk).update(demonstracao=False)
        resposta = self.client.get(self.url_loja())
        self.assertNotContains(resposta, 'loja e mesas fictícias')
        self.assertNotContains(resposta, 'noindex')

    def test_previa_do_link(self):
        resposta = self.client.get(self.url_loja())
        self.assertContains(resposta, '<meta property="og:title" content="Dalaran Games · agenda de mesas">', html=True)
        self.assertContains(resposta, 'content="2 mesas de RPG e tabuleiro nos próximos dias em Joinville.')
        self.assertContains(resposta, '<meta property="og:url" content="http://testserver/l/dalaran/">', html=True)
        self.assertContains(resposta, 'content="http://testserver/static/img/previa.png"')


class PaginaDaMesaTests(PaginasTestCase):
    def get(self, mesa=None):
        return self.client.get((mesa or self.mesa).get_absolute_url())

    def test_mostra_vagas_custo_e_nomes_publicos(self):
        resposta = self.get()
        self.assertContains(resposta, '2 vagas')
        self.assertContains(resposta, '~R$\u00a016 por pessoa')
        self.assertContains(resposta, 'dividido entre quem joga')
        self.assertNotContains(resposta, 'pela mesa')  # sem a conta (decisão de 2026-12-22)
        self.assertContains(resposta, 'Organizada por Bruno A.')
        self.assertContains(resposta, 'Ana S.')
        self.assertNotContains(resposta, 'Almeida')  # nome completo não aparece (LGPD)

    def test_botao_de_entrar_desativado_ate_o_m3(self):
        self.assertContains(self.get(), '<button type="button" class="btn btn-primary btn-lg" disabled>', html=False)

    def test_whatsapp_com_o_texto_da_mesa(self):
        resposta = self.get()
        link = resposta.context['link_whatsapp']
        self.assertContains(resposta, link.replace('&', '&amp;'))
        texto = unquote(link.removeprefix('https://wa.me/?text='))
        self.assertTrue(texto.startswith('Bora jogar? *Tormenta20: one-shot para iniciantes*\n'))
        self.assertTrue(texto.endswith(f'http://testserver/m/{self.mesa.pk}/'))

    def test_previa_do_link_com_dia_vagas_e_custo(self):
        resposta = self.get()
        descricao = resposta.context['previa']['descricao']
        self.assertTrue(descricao.endswith('Dalaran Games · 2 vagas · ~R$\u00a016 por pessoa'))
        self.assertContains(resposta, f'<meta property="og:description" content="{descricao}">', html=True)
        self.assertContains(resposta, '<meta property="og:title" content="Tormenta20: one-shot para iniciantes">', html=True)

    def test_mesa_cancelada_abre_com_aviso_e_sem_compartilhar(self):
        Mesa.objects.filter(pk=self.mesa.pk).update(status=Mesa.Status.CANCELADA)
        resposta = self.get()
        self.assertContains(resposta, 'Esta mesa foi cancelada')
        self.assertNotContains(resposta, 'Compartilhar no WhatsApp')
        self.assertNotContains(resposta, 'Entrar na mesa')

    def test_mesa_que_ja_aconteceu_abre_com_aviso(self):
        ontem = amanha_as(19) - timedelta(days=2)
        Mesa.objects.filter(pk=self.mesa.pk).update(inicio=ontem, fim=ontem + timedelta(hours=4))
        self.assertContains(self.get(), 'Esta mesa já aconteceu')

    def test_mesa_inexistente_da_404(self):
        self.assertEqual(self.client.get(reverse('mesas:mesa', kwargs={'pk': 999999})).status_code, 404)
