"""Testes das páginas (M2) e dos botões de entrar, sair e cancelar (M3).

O foco dos testes do projeto são as regras de negócio (test_agenda.py,
test_ocupacao.py...); aqui fica o que só existe na tela: o pedaço do HTMX, a
prévia do link, o aviso de demonstração e os nomes públicos.
"""

import re
from datetime import timedelta
from decimal import Decimal
from unittest import mock, skipUnless
from urllib.parse import parse_qsl, quote_plus, unquote

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import Client, RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone
from django.views.defaults import server_error

from mesas import services
from mesas.formatos import hora
from mesas.models import EventoLoja, Inscricao, Jogo, Loja, LojaMembro, Mesa

from .base import ANTES, LojaTestCase, as_, assert_pedaco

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
            demo_renovada_em=timezone.localdate(),  # em dia: as páginas não geram a agenda de exemplo por cima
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
        self.assertContains(resposta, 'Próxima mesa: <strong>amanhã, 19h</strong>')

    def test_com_uma_loja_de_demonstracao_na_lista_fica_fora_do_google(self):
        # A página cita uma loja real, com uma agenda inventada. Com lojas de verdade, ela aparece.
        self.assertContains(self.client.get(reverse('mesas:home')), '<meta name="robots" content="noindex">', html=True)
        Loja.objects.update(demonstracao=False)
        self.assertNotContains(self.client.get(reverse('mesas:home')), 'noindex')

    def test_quem_e_da_equipe_entra_direto_no_painel_e_ve_a_pagina_de_todo_mundo(self):
        runa = get_user_model().objects.create(username='runa')
        self.client.force_login(runa)
        self.assertNotContains(self.client.get(reverse('mesas:home')), 'titulo-minhas-lojas')  # ainda é só jogadora
        LojaMembro.objects.create(loja=self.loja, usuario=runa)
        resposta = self.client.get(reverse('mesas:home'))
        self.assertContains(resposta, '>Minha loja</h2>')
        self.assertContains(resposta, 'href="/l/dalaran/painel/"')
        self.assertContains(resposta, 'O que você quer jogar?')
        self.assertContains(resposta, f'href="{self.loja.get_absolute_url()}"')
        painel = self.client.get('/l/dalaran/painel/')
        self.assertContains(painel, 'href="/l/dalaran/dias/"')
        self.assertContains(painel, 'href="/l/dalaran/ajustes/"')
        outra = Loja.objects.create(nome='Yona', slug='yona', endereco='Rua', cidade='Joinville', lugares=10, modelo_cobranca='consumo')
        LojaMembro.objects.create(loja=outra, usuario=runa)
        self.assertContains(self.client.get(reverse('mesas:home')), '>Minhas lojas</h2>')

    def dado(self, tipo):
        """O dado do tipo, como a página o recebe (só existe com uma loja só)."""
        dado, = [d for d in self.client.get(reverse('mesas:home')).context['dados'] if d['tipo'] == tipo]
        return dado

    def test_um_dado_por_tipo_de_jogo_leva_para_a_agenda_filtrada(self):
        resposta = self.client.get(reverse('mesas:home'))
        self.assertContains(resposta, 'O que você quer jogar?')
        self.assertContains(resposta, 'href="/l/dalaran/?tipo=rpg"')
        self.assertContains(resposta, 'href="/l/dalaran/?tipo=tabuleiro"')
        self.assertContains(resposta, '<span class="cartao-detalhe">1 mesa</span>', count=2, html=True)

    def test_agenda_filtrada_sem_mesas_diz_o_tipo(self):
        Mesa.objects.all().delete()
        for tipo, nome in (('rpg', 'RPG'), ('tabuleiro', 'tabuleiro')):
            with self.subTest(tipo):
                self.assertContains(self.client.get(f'{self.loja.get_absolute_url()}?tipo={tipo}'),
                                    f'Nenhuma mesa de {nome} nos próximos dias.')

    def test_o_dado_conta_so_o_que_a_agenda_mostra(self):
        agora = timezone.now()
        dia = timedelta(days=1)

        def nova(inicio, **extra):
            Mesa.objects.create(loja=self.loja, jogo=self.tormenta, organizador=self.mestre, vagas=4, titulo='Mesa',
                                inicio=inicio, fim=inicio + timedelta(hours=2), **extra)
        nova(amanha_as(12) + 6 * dia)                                    # no 7º dia: conta
        nova(agora - timedelta(hours=1))                                 # acontecendo agora: conta
        nova(amanha_as(12) + 7 * dia)                                    # no 8º dia: fora da agenda
        nova(agora - 2 * dia)                                            # já acabou
        nova(amanha_as(15), status=Mesa.Status.CANCELADA)
        self.assertEqual(self.dado('rpg')['mesas'], 3)                   # as duas e a Tormenta
        agenda = self.client.get(self.dado('rpg')['url']).context['agenda']
        self.assertEqual(sum(1 for d in agenda for item in d.itens if item.mesa), 3)

    def test_sem_mesas(self):
        Mesa.objects.all().delete()
        resposta = self.client.get(reverse('mesas:home'))
        self.assertContains(resposta, '<span class="cartao-detalhe">Nenhuma mesa</span>', count=2, html=True)
        self.assertContains(resposta, 'Nenhuma mesa marcada')

    def test_a_proxima_mesa_ainda_nao_comecou_nem_foi_cancelada(self):
        Mesa.objects.filter(pk=self.mesa.pk).update(status=Mesa.Status.CANCELADA)
        agora = timezone.now()
        Mesa.objects.filter(pk=self.mesa_catan.pk).update(inicio=agora - timedelta(hours=1), fim=agora + timedelta(hours=1))
        self.assertContains(self.client.get(reverse('mesas:home')), 'Nenhuma mesa marcada')

    def test_com_duas_lojas_fica_so_a_lista(self):
        Loja.objects.create(nome='Yona', slug='yona', endereco='Rua', cidade='Joinville', lugares=10,
                            modelo_cobranca=Loja.ModeloCobranca.CONSUMO)
        resposta = self.client.get(reverse('mesas:home'))
        self.assertContains(resposta, 'Mesas de RPG e tabuleiro nas lojas</h1>')
        self.assertNotContains(resposta, 'O que você quer jogar?')
        self.assertContains(resposta, '/l/yona/')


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


class ComoChegarTests(PaginasTestCase):
    """O link para o mapa, na página da loja e na da mesa (2026-12-28)."""

    def test_leva_ao_mapa_com_a_loja_como_destino(self):
        self.loja.endereco = 'R. Fernando de Noronha, 212 - fundos'
        self.loja.save()
        link = f'https://www.google.com/maps/dir/?api=1&amp;destination={quote_plus(self.loja.nome)}%2C+R.+Fernando+de+Noronha%2C+212+-+fundos%2C+{quote_plus(self.loja.cidade)}'
        for pagina in (self.loja, self.mesa):
            with self.subTest(pagina):
                self.assertContains(self.client.get(pagina.get_absolute_url()), f'href="{link}"')

    def test_mesa_cancelada_ou_que_ja_passou_nao_mostra(self):
        Mesa.objects.filter(pk=self.mesa.pk).update(status=Mesa.Status.CANCELADA)
        self.assertNotContains(self.client.get(self.mesa.get_absolute_url()), 'Como chegar')
        mes = timedelta(days=30)
        Mesa.objects.filter(pk=self.mesa.pk).update(
            status=Mesa.Status.ABERTA, inicio=self.mesa.inicio - mes, fim=self.mesa.fim - mes)
        self.assertNotContains(self.client.get(self.mesa.get_absolute_url()), 'Como chegar')


class PaginaDaLojaTests(PaginasTestCase):
    def test_agenda_mostra_a_mesa_da_historia(self):
        resposta = self.client.get(self.url_loja())
        self.assertTemplateUsed(resposta, 'mesas/loja.html')
        self.assertContains(resposta, 'Tormenta20: one-shot para iniciantes')
        self.assertContains(resposta, '2 vagas')
        self.assertContains(resposta, '<span class="cartao-preco-valor"><span class="cartao-preco-moeda">R$</span> 20</span>', html=True)
        self.assertContains(resposta, '<span class="cartao-inicio">19h</span>', html=True)
        self.assertContains(resposta, '<span class="cartao-fim">até 23h</span>', html=True)
        self.assertContains(resposta, 'Amanhã')

    def test_mesa_lotada_mostra_a_lista_de_espera(self):
        User = get_user_model()
        for i in range(4):  # Catan: 3 vagas, então a 4ª pessoa vai para a espera
            Inscricao.objects.create(
                mesa=self.mesa_catan, usuario=User.objects.create(username=f'catan{i}'),
                status=Inscricao.Status.CONFIRMADO if i < 3 else Inscricao.Status.ESPERA,
            )
        # No cartão, uma pílula só (pedido de 2026-12-23).
        resposta = self.client.get(self.url_loja())
        self.assertContains(resposta, '<span class="situacao situacao-fila">Lista de espera, 1 na fila</span>', html=True)
        self.assertNotContains(resposta, 'Mesa lotada')
        pagina = self.client.get(self.mesa_catan.get_absolute_url())
        # Na página também, sem repetir a contagem (pedido de 2026-12-23).
        self.assertContains(pagina, '<span class="situacao situacao-fila">Lotada, 1 na fila</span>', html=True)
        self.assertNotContains(pagina, '3 de 3')
        self.assertNotContains(pagina, 'pessoa na lista de espera')
        self.assertContains(pagina, 'Entrar na lista de espera')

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
        assert_pedaco(self, resposta, '<section id="agenda"')
        self.assertNotContains(resposta, '<html')

    def test_voltar_no_navegador_sem_cache_recebe_a_pagina_inteira(self):
        resposta = self.client.get(self.url_loja(), headers={**HTMX, 'HX-History-Restore-Request': 'true'})
        self.assertTemplateUsed(resposta, 'base.html')

    def test_cache_do_navegador_separa_pagina_e_pedaco(self):
        self.assertIn('HX-Request', self.client.get(self.url_loja())['Vary'])

    def test_aviso_de_demonstracao_e_fora_do_google(self):
        resposta = self.client.get(self.url_loja())
        self.assertContains(resposta, 'mesas fictícias')
        self.assertContains(resposta, '<meta name="robots" content="noindex">', html=True)

    def test_loja_real_sem_aviso_e_indexavel(self):
        Loja.objects.filter(pk=self.loja.pk).update(demonstracao=False)
        resposta = self.client.get(self.url_loja())
        self.assertNotContains(resposta, 'mesas fictícias')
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
        self.assertContains(resposta, '<span class="preco">R$\u00a020</span>', html=True)  # R$ 80 ÷ 4 (ver test_preco.py)
        self.assertContains(resposta, '<span class="nota">se você entrar</span>', html=True)
        self.assertNotContains(resposta, 'pela mesa')  # sem a conta (decisão de 2026-12-22)
        # Quem organiza abre o título, com a peça e o nome.
        self.assertContains(resposta, 'class="cabecalho-peca"')
        self.assertContains(resposta, '<strong>Bruno A.</strong> organiza')
        self.assertContains(resposta, 'Ana S.')
        self.assertNotContains(resposta, 'Almeida')  # nome completo não aparece (LGPD)

    def test_sem_login_o_botao_leva_ao_login_e_volta_para_a_mesa(self):
        resposta = self.get()
        url = reverse('account_login') + f'?next=%2Fm%2F{self.mesa.pk}%2F%3Fde%3Dlink'
        self.assertContains(resposta, f'<a class="btn btn-primary btn-lg" href="{url}">Entrar na mesa</a>', html=True)
        self.assertNotContains(resposta, 'hx-post')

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
        self.assertTrue(descricao.endswith('Dalaran Games · 2 vagas · R$\u00a020 por pessoa'))
        self.assertContains(resposta, f'<meta property="og:description" content="{descricao}">', html=True)
        self.assertContains(resposta, '<meta property="og:title" content="Tormenta20: one-shot para iniciantes">', html=True)

    def test_quem_organizou_depois_da_mesa_e_na_cancelada(self):
        self.mesa.status = Mesa.Status.CANCELADA
        self.mesa.save()
        self.assertContains(self.get(), '<strong>Bruno A.</strong> organizava')
        self.mesa.status = Mesa.Status.ABERTA
        self.mesa.inicio -= timedelta(days=30)
        self.mesa.fim -= timedelta(days=30)
        self.mesa.save()
        self.assertContains(self.get(), '<strong>Bruno A.</strong> organizou')

    def test_mesa_cancelada_abre_com_aviso_e_sem_compartilhar(self):
        Mesa.objects.filter(pk=self.mesa.pk).update(status=Mesa.Status.CANCELADA)
        resposta = self.get()
        self.assertContains(resposta, 'Esta mesa foi cancelada')
        self.assertNotContains(resposta, 'Compartilhar no WhatsApp')
        self.assertNotContains(resposta, 'Entrar na mesa')

    def test_mesa_cancelada_nao_diz_que_a_pessoa_tem_lugar(self):
        Mesa.objects.filter(pk=self.mesa.pk).update(status=Mesa.Status.CANCELADA)
        caio = get_user_model().objects.create(username='caio', first_name='Caio')
        Inscricao.objects.create(mesa=self.mesa, usuario=caio, status=Inscricao.Status.ESPERA)
        for pessoa in (get_user_model().objects.get(username='j0'), caio):  # uma com lugar, a outra na espera
            self.client.force_login(pessoa)
            resposta = self.get()
            self.assertContains(resposta, 'Esta mesa foi cancelada')
            self.assertNotContains(resposta, 'Você está na')
            self.assertNotContains(resposta, 'class="lugar')

    def test_a_menos_de_30_min_a_lista_de_espera_fechou(self):
        inicio = timezone.now() + timedelta(minutes=20)
        Mesa.objects.filter(pk=self.mesa.pk).update(vagas=2, inicio=inicio, fim=inicio + timedelta(hours=4))
        caio = get_user_model().objects.create(username='caio', first_name='Caio')
        Inscricao.objects.create(mesa=self.mesa, usuario=caio, status=Inscricao.Status.ESPERA)
        self.client.force_login(caio)
        resposta = self.get()
        self.assertContains(resposta, 'A lista de espera fechou.')
        self.assertContains(resposta, 'Você não entrou desta vez.')
        self.assertNotContains(resposta, 'Se abrir uma vaga')
        resposta = self.client.get(reverse('mesas:minhas_mesas'))
        self.assertContains(resposta, 'Lista de espera fechada')
        self.assertNotContains(resposta, 'Lista de espera, em')

    def test_mesa_que_ja_aconteceu_abre_com_aviso(self):
        ontem = amanha_as(19) - timedelta(days=2)
        Mesa.objects.filter(pk=self.mesa.pk).update(inicio=ontem, fim=ontem + timedelta(hours=4))
        self.assertContains(self.get(), 'Esta mesa já aconteceu')

    def test_mesa_inexistente_da_404(self):
        resposta = self.client.get(reverse('mesas:mesa', kwargs={'pk': 999999}))
        self.assertContains(resposta, 'Esta mesa não existe mais', status_code=404)
        self.assertContains(resposta, f'href="{reverse("mesas:home")}">Ver as mesas</a>', status_code=404)


class LugaresNaPaginaDaMesaTests(PaginasTestCase):
    """Os hexágonos: quem entrou, os lugares livres e o "+" que faz o mesmo que o botão."""

    def pagina(self):
        return self.client.get(self.mesa.get_absolute_url())

    def test_um_por_lugar_com_quem_entrou(self):
        resposta = self.pagina()  # 4 vagas, 2 confirmados
        self.assertContains(resposta, 'class="assento assento-ocupado"', count=2)
        self.assertContains(resposta, 'class="assento assento-livre"', count=2)
        self.assertContains(resposta, 'style="--colunas: 4"')

    def test_sem_login_o_lugar_livre_leva_ao_login(self):
        resposta = self.pagina()
        url = resposta.context['url_de_entrar']
        self.assertContains(resposta, f'<a class="assento-toque" href="{url}" tabindex="-1"></a>', count=2, html=True)

    def test_com_login_o_lugar_livre_envia_o_formulario_do_botao(self):
        self.client.force_login(get_user_model().objects.create(username='caio', first_name='Caio'))
        resposta = self.pagina()
        self.assertContains(resposta, '<form id="form-entrar" method="post"', count=1)
        self.assertContains(resposta, '<button type="submit" form="form-entrar" class="assento-toque" tabindex="-1"></button>',
                            count=2, html=True)

    def test_quem_organiza_nao_entra_na_propria_mesa(self):
        self.client.force_login(self.mestre)
        self.assertNotContains(self.pagina(), 'assento-toque')

    def test_mesa_que_ja_aconteceu_mostra_so_quem_tinha_lugar(self):
        ontem = timezone.now() - timedelta(days=1)
        Mesa.objects.filter(pk=self.mesa.pk).update(inicio=ontem, fim=ontem + timedelta(hours=4))
        resposta = self.pagina()
        self.assertContains(resposta, 'class="assento assento-ocupado"', count=2)
        self.assertNotContains(resposta, 'assento-livre')

    def test_acima_de_10_lugares_os_nomes_em_pilulas(self):
        Mesa.objects.filter(pk=self.mesa.pk).update(vagas=12)
        resposta = self.pagina()
        self.assertContains(resposta, '<ul class="jogadores">')
        self.assertNotContains(resposta, 'class="assentos"')


    def test_loja_cheia_diz_o_motivo_uma_vez(self):
        EventoLoja.objects.create(loja=self.loja, titulo='Torneio', inicio=self.mesa.inicio, fim=self.mesa.fim,
                                  lugares=services.lugares_livres(self.loja, self.mesa.inicio, self.mesa.fim))
        resposta = self.pagina()
        self.assertContains(resposta, '<span class="situacao situacao-fila">Loja cheia nesse horário</span>', count=1, html=True)
        self.assertContains(resposta, 'class="assento assento-fechado"', count=2)
        self.assertContains(resposta, 'Entrar na lista de espera')


class EntrarESairPelaPaginaTests(PaginasTestCase):
    """Os botões da página da mesa (as regras em si estão em test_participacao.py)."""

    def setUp(self):
        self.caio = get_user_model().objects.create(username='caio', first_name='Caio', last_name='Souza')
        self.client.force_login(self.caio)

    def url(self, nome, mesa=None):
        return reverse(f'mesas:{nome}', kwargs={'pk': (mesa or self.mesa).pk})

    def inscricao(self, usuario=None):
        return Inscricao.objects.get(mesa=self.mesa, usuario=usuario or self.caio)

    def test_entrar_pelo_htmx_devolve_so_o_miolo_com_o_lugar_da_pessoa(self):
        resposta = self.client.post(self.url('entrar'), headers=HTMX)
        self.assertEqual(self.inscricao().status, Inscricao.Status.CONFIRMADO)
        assert_pedaco(self, resposta, '<div id="mesa-corpo">')
        self.assertContains(resposta, '<strong>Você está na mesa!</strong> No dia, faça <span class="text-nowrap">check-in</span> na loja a partir das 18h30.')
        self.assertContains(resposta, 'class="assento assento-ocupado assento-voce"', count=1)
        self.assertNotContains(resposta, 'Caio S.')  # a peça da pessoa diz "Você"
        self.assertNotContains(resposta, 'assento-toque')  # já está dentro: o lugar livre não convida
        self.assertContains(resposta, 'Última vaga')  # 4 vagas, agora 3 confirmados
        self.assertIn('HX-Request', resposta['Vary'])

    def test_sem_javascript_entrar_volta_para_a_pagina_da_mesa(self):
        resposta = self.client.post(self.url('entrar'))
        self.assertRedirects(resposta, self.mesa.get_absolute_url())
        self.assertEqual(self.inscricao().status, Inscricao.Status.CONFIRMADO)

    def test_mesa_lotada_mostra_a_posicao_na_espera(self):
        Mesa.objects.filter(pk=self.mesa.pk).update(vagas=2)
        resposta = self.client.get(self.mesa.get_absolute_url())
        self.assertContains(resposta, 'Entrar na lista de espera')
        resposta = self.client.post(self.url('entrar'), headers=HTMX)
        self.assertContains(resposta, 'Você está na lista de espera, em 1º.')
        self.assertContains(resposta, 'Sair da lista de espera')
        self.assertContains(resposta, 'hx-confirm="Sair da lista de espera? Se voltar, você vai para o fim da fila."')
        self.assertNotContains(resposta, 'A última vaga acabou')  # a página já oferecia a lista de espera
        resposta = self.client.post(self.url('sair'), headers=HTMX)
        self.assertContains(resposta, 'Você saiu da lista de espera.')

    def test_outra_pessoa_pega_a_ultima_vaga_antes(self):
        # A página mostrava "Entrar na mesa"; quando a pessoa tocou, a vaga já era de outra.
        self.assertContains(self.client.get(self.mesa.get_absolute_url()), '<input type="hidden" name="acao" value="entrar">')
        Mesa.objects.filter(pk=self.mesa.pk).update(vagas=2)
        resposta = self.client.post(self.url('entrar'), {'acao': 'entrar'}, headers=HTMX)
        self.assertContains(resposta, 'A última vaga acabou de ser ocupada.')
        self.assertContains(resposta, 'Você está na lista de espera, em 1º.')

    def test_sair_da_mesa_pede_confirmacao_e_libera_a_vaga(self):
        self.client.post(self.url('entrar'))
        resposta = self.client.get(self.mesa.get_absolute_url())
        self.assertContains(resposta, 'hx-confirm="Sair da mesa? Outra pessoa pode ficar com a sua vaga."')
        resposta = self.client.post(self.url('sair'), headers=HTMX)
        self.assertEqual(self.inscricao().status, Inscricao.Status.CANCELADO)
        self.assertContains(resposta, 'Você saiu da mesa.')
        self.assertContains(resposta, 'Entrar na mesa')

    def test_sair_sem_javascript_tambem_confirma(self):
        self.client.post(self.url('entrar'))
        self.assertContains(self.client.post(self.url('sair'), follow=True), 'Você saiu da mesa.')

    def test_recusa_aparece_no_miolo(self):
        # Caio já está na Catan, no mesmo horário: uma pessoa ocupa um lugar só por vez.
        Inscricao.objects.create(mesa=self.mesa_catan, usuario=self.caio, status=Inscricao.Status.CONFIRMADO)
        resposta = self.client.post(self.url('entrar'), headers=HTMX)
        self.assertContains(resposta, 'Você já está na mesa &quot;Catan com regras explicadas&quot; nesse horário')
        self.assertContains(resposta, 'alert-danger')
        self.assertContains(resposta, 'role="alert" tabindex="-1" autofocus')  # o HTMX leva a tela até a recusa
        self.assertFalse(Inscricao.objects.filter(mesa=self.mesa, usuario=self.caio).exists())

    def test_recusa_sem_javascript_vira_mensagem(self):
        resposta = self.client.post(self.url('sair'), follow=True)
        self.assertContains(resposta, 'Você não está nesta mesa.')

    def test_sessao_vencida_vai_para_o_login(self):
        self.client.logout()
        login = reverse('account_login') + f'?next=%2Fm%2F{self.mesa.pk}%2F'
        self.assertRedirects(self.client.post(self.url('entrar')), login, fetch_redirect_response=False)
        resposta = self.client.post(self.url('entrar'), headers=HTMX)
        self.assertEqual(resposta['HX-Redirect'], login)  # a página inteira vai para o login

    def test_so_aceita_post(self):
        self.assertEqual(self.client.get(self.url('entrar')).status_code, 405)


class CancelarPelaPaginaTests(PaginasTestCase):
    def test_quem_organiza_ve_o_botao_e_cancela(self):
        self.client.force_login(self.mestre)
        resposta = self.client.get(self.mesa.get_absolute_url())
        self.assertContains(resposta, '<strong>Você</strong> organiza', count=1)
        self.assertNotContains(resposta, 'organiza esta mesa')  # o título já disse
        self.assertContains(resposta, 'Cancelar a mesa')
        resposta = self.client.post(reverse('mesas:cancelar', kwargs={'pk': self.mesa.pk}), headers=HTMX)
        self.assertEqual(resposta['HX-Redirect'], self.mesa.get_absolute_url())
        self.mesa.refresh_from_db()
        self.assertEqual(self.mesa.status, Mesa.Status.CANCELADA)
        resposta = self.client.get(self.mesa.get_absolute_url())
        self.assertContains(resposta, 'Avise quem estava inscrito.', count=1)
        self.assertNotContains(resposta, 'pela loja')
        self.assertContains(resposta, 'class="alert', count=1)  # um aviso só, sem a mensagem repetida

    def test_a_equipe_da_loja_cancela_e_a_pagina_conta_a_cada_um(self):
        runa = get_user_model().objects.create(username='runa', first_name='Runa')
        LojaMembro.objects.create(loja=self.loja, usuario=runa)
        self.client.force_login(runa)
        # A pergunta diz de quem é a mesa: a pessoa está cancelando a de outra.
        self.assertContains(self.client.get(self.mesa.get_absolute_url()), 'hx-confirm="Cancelar a mesa de Bruno A.?')
        self.client.post(reverse('mesas:cancelar', kwargs={'pk': self.mesa.pk}), headers=HTMX)
        ana = get_user_model().objects.get(username='j0')
        for pessoa, texto in (
            (runa, 'Avise quem ia jogar'),
            (self.mestre, 'Fale com a equipe para saber o motivo.'),
            (ana, 'Veja as outras mesas da Dalaran Games'),
            (None, 'Veja as outras mesas da Dalaran Games'),
        ):
            with self.subTest(pessoa=pessoa and pessoa.username):
                self.client.force_login(pessoa) if pessoa else self.client.logout()
                resposta = self.client.get(self.mesa.get_absolute_url())
                self.assertContains(resposta, 'Esta mesa foi cancelada pela loja.')
                self.assertContains(resposta, texto)
                self.assertContains(resposta, 'class="alert', count=1)
                self.assertContains(resposta, 'Avise', count=1 if pessoa == runa else 0)
        for pessoa in (self.mestre, ana):
            self.client.force_login(pessoa)
            self.assertContains(self.client.get(reverse('mesas:minhas_mesas')), 'situacao-cancelada">Pela loja</span>')

    def test_quem_so_joga_nao_ve_nem_cancela(self):
        self.client.force_login(get_user_model().objects.get(username='j0'))
        self.assertNotContains(self.client.get(self.mesa.get_absolute_url()), 'Cancelar a mesa')
        resposta = self.client.post(reverse('mesas:cancelar', kwargs={'pk': self.mesa.pk}), follow=True)
        self.assertContains(resposta, 'Só quem organiza e a equipe da loja podem cancelar a mesa.')
        self.mesa.refresh_from_db()
        self.assertEqual(self.mesa.status, Mesa.Status.ABERTA)


class MinhasMesasPaginaTests(PaginasTestCase):
    """A página em si; quais mesas entram e em que ordem está em test_minhas_mesas.py."""

    def test_pede_login(self):
        resposta = self.client.get(reverse('mesas:minhas_mesas'))
        self.assertRedirects(resposta, reverse('account_login') + '?next=/minhas-mesas/', fetch_redirect_response=False)

    def test_mostra_o_lugar_da_pessoa_em_cada_mesa(self):
        ana = get_user_model().objects.get(username='j0')
        Inscricao.objects.create(mesa=self.mesa_catan, usuario=ana, status=Inscricao.Status.ESPERA)
        Mesa.objects.filter(pk=self.mesa_catan.pk).update(status=Mesa.Status.CANCELADA)
        self.client.force_login(ana)
        resposta = self.client.get(reverse('mesas:minhas_mesas'))
        self.assertContains(resposta, '<a class="barra-link" href="/minhas-mesas/">Minhas mesas</a>', html=True)
        self.assertContains(resposta, 'Você está na mesa')  # a Tormenta
        self.assertContains(resposta, '<span class="cartao-inicio">19h</span>', html=True)
        self.assertContains(resposta, '<span class="cartao-preco-moeda">R$</span> 26,67')  # R$ 80 ÷ 3, com ela
        self.assertContains(resposta, 'Canceladas</h2>')  # a Catan, numa linha, fora das próximas
        self.assertContains(resposta, '<span class="situacao situacao-cancelada">Por Bruno A.</span>', html=True)
        self.assertContains(resposta, 'cartao-mesa', count=1)

    def test_lista_de_espera_com_a_posicao_e_quem_organiza(self):
        caio = get_user_model().objects.create(username='caio', first_name='Caio')
        Mesa.objects.filter(pk=self.mesa.pk).update(vagas=2)
        Inscricao.objects.create(mesa=self.mesa, usuario=caio, status=Inscricao.Status.ESPERA)
        self.client.force_login(caio)
        self.assertContains(self.client.get(reverse('mesas:minhas_mesas')), 'Lista de espera, em 1º')
        self.client.force_login(self.mestre)
        self.assertContains(self.client.get(reverse('mesas:minhas_mesas')), 'Você organiza', count=2)

    def test_sem_mesas_convida_a_procurar_ou_criar(self):
        self.client.force_login(get_user_model().objects.create(username='nova'))
        resposta = self.client.get(reverse('mesas:minhas_mesas'))
        self.assertContains(resposta, 'Você não está em nenhuma mesa marcada.')
        self.assertContains(resposta, f'href="{reverse("mesas:criar_mesa")}">Criar mesa</a>')
        self.assertNotContains(resposta, 'Passadas')


class TextosDaMesaTests(PaginasTestCase):
    """Os textos e a ordem dos botões mudam com o momento da mesa."""

    def pagina(self):
        return self.client.get(self.mesa.get_absolute_url())

    def test_quem_tinha_lugar_na_mesa_que_ja_aconteceu(self):
        ontem = timezone.now() - timedelta(days=1)
        Mesa.objects.filter(pk=self.mesa.pk).update(inicio=ontem, fim=ontem + timedelta(hours=4))
        resposta = self.pagina()
        self.assertContains(resposta, 'Quem tinha lugar')
        self.assertNotContains(resposta, 'Quem vai jogar')

    def test_a_contagem_so_aparece_sem_os_lugares_a_vista(self):
        contagem = '<span class="{}">2 de {} jogadores confirmados</span>'
        self.assertContains(self.pagina(), contagem.format('visually-hidden', 4), html=True)
        Mesa.objects.filter(pk=self.mesa.pk).update(vagas=12)  # acima de 10 lugares, só o texto
        self.assertContains(self.pagina(), contagem.format('nota', 12), html=True)

    def test_o_texto_sob_o_botao_so_promete_lugar_se_ha_vaga(self):
        self.assertContains(self.pagina(), 'Para garantir o lugar, entre no site; é rapidinho.')
        Mesa.objects.filter(pk=self.mesa.pk).update(vagas=2)  # lotada
        resposta = self.pagina()
        self.assertContains(resposta, 'Para ficar na fila, entre no site; é rapidinho.')
        self.assertNotContains(resposta, 'garantir o lugar')

    def test_a_pergunta_do_cancelar_vai_para_a_janela_do_site(self):
        self.client.force_login(self.mestre)
        resposta = self.pagina()
        self.assertContains(resposta, '<dialog class="confirmacao" data-confirmacao', count=1)
        self.assertContains(resposta, 'js/confirmacao')
        self.assertContains(resposta, 'data-pergunta="Cancelar a mesa?" data-detalhe="Ela fica marcada como cancelada '
                                      'para quem abrir o link, e não dá para desfazer." data-perigo')

    def test_cancelada_nao_lista_jogadores(self):
        Mesa.objects.filter(pk=self.mesa.pk).update(status=Mesa.Status.CANCELADA)
        resposta = self.pagina()
        self.assertNotContains(resposta, 'Quem vai jogar')
        self.assertNotContains(resposta, 'class="jogadores"')
        self.assertNotContains(resposta, 'class="assentos"')

    def test_quem_organiza_chama_gente_mesmo_com_o_checkin_aberto(self):
        agora = timezone.now()
        Mesa.objects.filter(pk=self.mesa.pk).update(inicio=agora + timedelta(minutes=20), fim=agora + timedelta(hours=5))
        self.client.force_login(self.mestre)
        resposta = self.pagina()
        self.assertContains(resposta, 'Chamar amigos no WhatsApp', count=1)
        self.assertRegex(resposta.content.decode(), r'btn-primary btn-lg"[^>]*>Chamar amigos no WhatsApp')

    def test_a_loja_que_organiza_chama_gente_antes_de_mostrar_o_qr(self):
        LojaMembro.objects.create(loja=self.loja, usuario=self.mestre)
        self.client.force_login(self.mestre)
        resposta = self.pagina()
        html = resposta.content.decode()
        self.assertContains(resposta, 'Chamar amigos no WhatsApp', count=1)
        self.assertLess(html.index('Chamar amigos no WhatsApp'), html.index('Mostrar QR do check-in'))

    def test_com_o_checkin_aberto_o_qr_vem_primeiro(self):
        agora = timezone.now()
        Mesa.objects.filter(pk=self.mesa.pk).update(inicio=agora + timedelta(minutes=20), fim=agora + timedelta(hours=5))
        LojaMembro.objects.create(loja=self.loja, usuario=self.mestre)
        self.client.force_login(self.mestre)
        resposta = self.pagina()
        html = resposta.content.decode()
        self.assertContains(resposta, 'Chamar amigos no WhatsApp', count=1)
        self.assertLess(html.index('Mostrar QR do check-in'), html.index('Chamar amigos no WhatsApp'))

    def test_tela_de_entrar_diz_para_qual_mesa_a_pessoa_volta(self):
        for destino in (self.mesa.get_absolute_url(),
                        reverse('mesas:checkin', kwargs={'pk': self.mesa.pk, 'token': self.mesa.checkin_token})):
            with self.subTest(destino=destino):
                resposta = self.client.get(reverse('account_login'), {'next': destino})
                self.assertContains(resposta, 'Depois você volta para a mesa')
                self.assertContains(resposta, self.mesa.titulo)

    def test_tela_de_entrar_sem_mesa_no_destino(self):
        for destino in ('', '/perfil/', '/m/999999/', '/nao-existe/', f'https://outro.com/m/{self.mesa.pk}/'):
            with self.subTest(destino=destino):
                resposta = self.client.get(reverse('account_login'), {'next': destino})
                self.assertEqual(resposta.status_code, 200)
                self.assertNotContains(resposta, 'Depois você volta para a mesa')


@skipUnless(settings.LOGIN_POR_EMAIL, 'login por e-mail desligado (LOGIN_POR_EMAIL)')
class BoasVindasTests(PaginasTestCase):
    """Depois do login, a mensagem não pode parecer que a pessoa já entrou na mesa."""

    def entrar_no_site(self, destino):
        resposta = self.client.post(reverse('account_request_login_code'), {'email': 'ana@example.org', 'next': destino})
        codigo = re.search(r'\b\d{6}\b', mail.outbox[-1].body).group()
        return self.client.post(resposta['Location'], {'code': codigo}, follow=True)

    def setUp(self):
        cache.clear()  # o limite de códigos por minuto (allauth) fica no cache, que passa de um teste para o outro
        self.ana = get_user_model().objects.create(username='ana', email='ana@example.org', first_name='Ana')

    def test_na_mesa_com_vaga_diz_o_que_falta(self):
        resposta = self.entrar_no_site(self.mesa.get_absolute_url())
        self.assertContains(resposta, 'Oi, Ana! Agora é só entrar na mesa.')
        self.assertFalse(Inscricao.objects.filter(usuario=self.ana).exists())  # entrar no site não inscreve

    def test_na_mesa_lotada_fala_da_lista_de_espera(self):
        Mesa.objects.filter(pk=self.mesa.pk).update(vagas=2)
        self.assertContains(self.entrar_no_site(self.mesa.get_absolute_url()),
                            'Oi, Ana! Agora é só entrar na fila.')

    def test_quem_ja_esta_na_mesa_ou_vai_para_outra_pagina_so_e_cumprimentado(self):
        Inscricao.objects.create(mesa=self.mesa, usuario=self.ana, status=Inscricao.Status.CONFIRMADO)
        for destino in (self.mesa.get_absolute_url(), reverse('mesas:home'), ''):
            with self.subTest(destino=destino):
                self.assertContains(self.entrar_no_site(destino), 'Oi, Ana! Você entrou no site.')
                self.client.logout()


class MesaComCheckinAberto(PaginasTestCase):
    """Uma mesa que começa daqui a 20 min (o check-in já abriu), com a Ana confirmada."""

    def setUp(self):
        agora = timezone.now()
        self.ana = get_user_model().objects.get(username='j0')
        # Começa daqui a 20 min: o check-in (30 min antes) já está aberto.
        self.agora = Mesa.objects.create(
            loja=self.loja, jogo=self.catan, organizador=self.mestre, vagas=3,
            titulo='Catan agora', inicio=agora + timedelta(minutes=20), fim=agora + timedelta(hours=4),
        )
        Inscricao.objects.create(mesa=self.agora, usuario=self.ana, status=Inscricao.Status.CONFIRMADO)
        self.url = reverse('mesas:checkin', kwargs={'pk': self.agora.pk, 'token': self.agora.checkin_token})


class CheckinPelaPaginaTests(MesaComCheckinAberto):
    """Ler o QR abre /m/<id>/checkin/<token>/ (as regras estão em test_checkin.py)."""

    def test_sem_login_entra_no_site_e_volta_para_o_checkin(self):
        resposta = self.client.get(self.url)
        self.assertRedirects(resposta, f"{reverse('account_login')}?next={self.url}", fetch_redirect_response=False)

    def test_ler_o_qr_confirma_a_presenca_e_ler_de_novo_mostra_o_horario(self):
        self.client.force_login(self.ana)
        resposta = self.client.get(self.url)
        self.assertContains(resposta, 'Presença confirmada!')
        self.assertContains(resposta, 'Catan agora')
        self.assertIn('no-cache', resposta['Cache-Control'])
        self.assertIsNotNone(Inscricao.objects.get(mesa=self.agora, usuario=self.ana).checkin_em)
        self.assertContains(self.client.get(self.url), 'Você já fez check-in às')

    def test_qr_de_outra_mesa_da_404(self):
        self.client.force_login(self.ana)
        url = reverse('mesas:checkin', kwargs={'pk': self.agora.pk, 'token': self.mesa.checkin_token})
        self.assertContains(self.client.get(url), 'Este QR code não funcionou', status_code=404)

    def test_recusa_mostra_o_motivo_e_o_caminho_para_a_mesa(self):
        self.client.force_login(get_user_model().objects.create(username='zeca'))
        resposta = self.client.get(self.url)
        self.assertContains(resposta, 'Você não está nesta mesa.')
        self.assertContains(resposta, 'Fale com quem organiza.')
        self.assertContains(resposta, f'href="{self.agora.get_absolute_url()}"')

    def test_a_pagina_da_mesa_mostra_a_presenca_e_o_sair_ja_fechou(self):
        self.client.force_login(self.ana)
        resposta = self.client.get(self.agora.get_absolute_url())
        self.assertContains(resposta, 'O <span class="text-nowrap">check-in</span> está aberto.')
        self.assertContains(resposta, 'A saída fechou 30 min antes do início.')
        self.assertNotContains(resposta, 'Sair da mesa')
        self.client.get(self.url)
        resposta = self.client.get(self.agora.get_absolute_url())
        self.assertContains(resposta, 'Presença confirmada às')
        self.assertNotContains(resposta, 'A saída fechou')
        self.assertNotContains(resposta, 'Sair da mesa')

    def test_minhas_mesas_diz_quem_jogou_e_quem_ficou_sem_checkin(self):
        ontem = timezone.now() - timedelta(days=1)
        Mesa.objects.filter(pk=self.agora.pk).update(inicio=ontem, fim=ontem + timedelta(hours=3))
        self.client.force_login(self.ana)
        self.assertContains(self.client.get(reverse('mesas:minhas_mesas')), 'Sem check-in')
        Inscricao.objects.filter(mesa=self.agora, usuario=self.ana).update(checkin_em=ontem)
        self.assertContains(self.client.get(reverse('mesas:minhas_mesas')), 'Você jogou')


class QrDoCheckinPaginaTests(MesaComCheckinAberto):
    """A tela /m/<id>/qr/ e o pedaço de quem já chegou (o HTMX pede a cada 5 s)."""

    def setUp(self):
        super().setUp()
        self.equipe = get_user_model().objects.create(username='equipe', first_name='Equipe')
        LojaMembro.objects.create(loja=self.loja, usuario=self.equipe)

    def url_qr(self, nome='qr_da_mesa'):
        return reverse(f'mesas:{nome}', kwargs={'pk': self.agora.pk})

    def test_a_equipe_ve_o_qr_com_o_endereco_do_checkin(self):
        from mesas import qr
        self.client.force_login(self.equipe)
        with mock.patch('mesas.views.qr.svg', wraps=qr.svg) as gerar:
            resposta = self.client.get(self.url_qr())
        # O QR leva ao check-in desta mesa, com o endereço completo (o celular abre direto).
        gerar.assert_called_once_with(f'http://testserver{self.url}')
        self.assertContains(resposta, '<svg class="qr-imagem"')
        self.assertContains(resposta, 'Check-in aberto até as')
        self.assertContains(resposta, 'Imprimir')

    def test_a_pagina_da_mesa_tem_o_botao_so_para_a_equipe(self):
        self.client.force_login(self.equipe)
        self.assertContains(self.client.get(self.agora.get_absolute_url()), 'Mostrar QR do check-in')
        for pessoa, orientacao in ((self.ana, 'Peça o QR code da mesa à equipe da loja'),
                                   (self.mestre, 'a equipe da loja mostra o QR code aos jogadores')):
            with self.subTest(pessoa.username):
                self.client.force_login(pessoa)
                resposta = self.client.get(self.agora.get_absolute_url())
                self.assertNotContains(resposta, 'Mostrar QR do check-in')
                self.assertNotIn(self.agora.checkin_token, resposta.content.decode())
                self.assertContains(resposta, orientacao)

    def test_jogador_e_quem_organiza_nao_veem_o_qr(self):
        for pessoa in (self.ana, self.mestre):
            with self.subTest(pessoa.username):
                self.client.force_login(pessoa)
                resposta = self.client.get(self.url_qr())
                self.assertContains(resposta, 'Só a equipe da loja mostra o QR code', status_code=403)
                self.assertNotIn(self.agora.checkin_token, resposta.content.decode())

    def test_sem_login_vai_entrar(self):
        self.assertRedirects(self.client.get(self.url_qr()), f"{reverse('account_login')}?next={self.url_qr()}",
                             fetch_redirect_response=False)

    def test_quem_ja_chegou_atualiza_ate_o_fim_da_mesa(self):
        self.client.force_login(self.equipe)
        resposta = self.client.get(self.url_qr('presenca_da_mesa'), headers=HTMX)
        assert_pedaco(self, resposta, '<section id="presenca"')
        self.assertContains(resposta, '0 de 1')
        self.assertContains(resposta, 'hx-trigger="every 5s [!document.hidden]"')
        Inscricao.objects.filter(mesa=self.agora, usuario=self.ana).update(checkin_em=timezone.now())
        self.assertContains(self.client.get(self.url_qr('presenca_da_mesa'), headers=HTMX), '1 de 1')
        # Mesa acabou: o pedaço volta sem o hx-trigger, e o HTMX para de perguntar.
        ontem = timezone.now() - timedelta(days=1)
        Mesa.objects.filter(pk=self.agora.pk).update(inicio=ontem, fim=ontem + timedelta(hours=3))
        self.assertNotContains(self.client.get(self.url_qr('presenca_da_mesa'), headers=HTMX), 'hx-trigger')

    def test_so_muda_a_peca_de_quem_acabou_de_chegar(self):
        # O HTMX troca a lista a cada 5 s e anima quem mantém o id e muda de classe (chegadas.css).
        self.client.force_login(self.equipe)
        ana = Inscricao.objects.get(mesa=self.agora, usuario=self.ana)
        espera = f'<li class="assento assento-aguarda" id="chegada-{ana.pk}">'
        for nome in ('qr_da_mesa', 'presenca_da_mesa'):  # na página e no pedaço
            with self.subTest(nome):
                resposta = self.client.get(self.url_qr(nome))
                self.assertContains(resposta, espera)
                self.assertContains(resposta, 'ainda não chegou')
        ana.checkin_em = timezone.now()
        ana.save()
        resposta = self.client.get(self.url_qr('presenca_da_mesa'), headers=HTMX)
        self.assertContains(resposta, f'<li class="assento" id="chegada-{ana.pk}">')
        self.assertContains(resposta, f'chegou às</span> {hora(ana.checkin_em)}')
        self.assertNotContains(resposta, 'ainda não chegou')

    def test_o_prazo_do_checkin_acompanha_o_relogio(self):
        # Vai no pedaço que se atualiza: quem abre a tela antes da hora vê o check-in abrir.
        self.client.force_login(self.equipe)
        agora = timezone.now()
        for inicio, prazo in ((agora + timedelta(hours=3), '</span> abre às'),
                              (agora + timedelta(minutes=20), 'Check-in aberto até as'),
                              (agora - timedelta(hours=4), '</span> fechou às')):
            with self.subTest(prazo):
                Mesa.objects.filter(pk=self.agora.pk).update(inicio=inicio, fim=inicio + timedelta(hours=3))
                self.assertContains(self.client.get(self.url_qr('presenca_da_mesa'), headers=HTMX), prazo)

    def test_mesa_cancelada_com_a_tela_aberta_recarrega_e_diz_que_o_codigo_nao_vale(self):
        self.client.force_login(self.equipe)
        Mesa.objects.filter(pk=self.agora.pk).update(status=Mesa.Status.CANCELADA)
        resposta = self.client.get(self.url_qr('presenca_da_mesa'), headers=HTMX)
        self.assertEqual(resposta['HX-Refresh'], 'true')  # serve à tela do QR e à página da mesa
        pagina = self.client.get(self.url_qr())
        self.assertContains(pagina, 'Esta mesa foi cancelada')
        self.assertNotContains(pagina, 'hx-trigger')  # e não pergunta mais

    def test_sem_ninguem_na_mesa_nao_ha_conta(self):
        Inscricao.objects.filter(mesa=self.agora).delete()
        self.client.force_login(self.equipe)
        resposta = self.client.get(self.url_qr())
        self.assertContains(resposta, 'Ninguém tem lugar na mesa ainda.')
        self.assertNotContains(resposta, '0 de 0')

    def test_com_mais_de_10_pessoas_os_nomes_vao_em_pilulas(self):
        Mesa.objects.filter(pk=self.agora.pk).update(vagas=11)
        for n in range(10):
            pessoa = get_user_model().objects.create(username=f'extra{n}', first_name=f'Pessoa{n}')
            Inscricao.objects.create(mesa=self.agora, usuario=pessoa, status=Inscricao.Status.CONFIRMADO,
                                     checkin_em=timezone.now() if n == 0 else None)
        self.client.force_login(self.equipe)
        resposta = self.client.get(self.url_qr())
        self.assertContains(resposta, '1 de 11')
        self.assertContains(resposta, 'class="jogador-chegou"', count=1)
        self.assertNotContains(resposta, 'assento-aguarda')

    def test_sem_acesso_o_htmx_para_de_perguntar(self):
        self.assertEqual(self.client.get(self.url_qr('presenca_da_mesa'), headers=HTMX).status_code, 286)  # sem login
        self.client.force_login(get_user_model().objects.create(username='zeca'))
        self.assertEqual(self.client.get(self.url_qr('presenca_da_mesa'), headers=HTMX).status_code, 286)

    def test_quem_esta_na_mesa_ve_quem_ja_chegou_sem_o_codigo(self):
        for pessoa in (self.ana, self.mestre, self.equipe):
            with self.subTest(pessoa.username):
                self.client.force_login(pessoa)
                for resposta in (self.client.get(self.agora.get_absolute_url()),
                                 self.client.get(self.url_qr('presenca_da_mesa'), headers=HTMX)):
                    self.assertContains(resposta, 'Quem já chegou')
                    self.assertContains(resposta, '0 de 1')
                    self.assertContains(resposta, f'hx-get="{self.url_qr("presenca_da_mesa")}"')
                    self.assertNotIn(self.agora.checkin_token, resposta.content.decode())

    def test_quem_esta_de_fora_ou_na_espera_nao_ve_quem_ja_chegou(self):
        espera = get_user_model().objects.create(username='espera')
        Inscricao.objects.create(mesa=self.agora, usuario=espera, status=Inscricao.Status.ESPERA)
        for pessoa in (None, get_user_model().objects.create(username='zeca'), espera):
            with self.subTest(pessoa):
                self.client.logout()
                if pessoa:
                    self.client.force_login(pessoa)
                self.assertNotContains(self.client.get(self.agora.get_absolute_url()), 'Quem já chegou')
                self.assertEqual(self.client.get(self.url_qr('presenca_da_mesa'), headers=HTMX).status_code, 286)

    def test_antes_do_checkin_e_depois_da_mesa_a_pagina_mostra_os_lugares_de_sempre(self):
        self.client.force_login(self.ana)
        for inicio in (timezone.now() + timedelta(hours=3), timezone.now() - timedelta(hours=5)):
            Mesa.objects.filter(pk=self.agora.pk).update(inicio=inicio, fim=inicio + timedelta(hours=3))
            self.assertNotContains(self.client.get(self.agora.get_absolute_url()), 'Quem já chegou')


class PainelDaLojaPaginaTests(PaginasTestCase):
    """As páginas /l/<slug>/painel/ e /painel/analise/ (as contas estão em test_painel.py)."""

    def setUp(self):
        self.equipe = get_user_model().objects.create(username='equipe', first_name='Equipe')
        LojaMembro.objects.create(loja=self.loja, usuario=self.equipe, papel=LojaMembro.Papel.DONO)
        self.url = reverse('mesas:painel', kwargs={'slug': 'dalaran'})
        self.analise = reverse('mesas:analise', kwargs={'slug': 'dalaran'})

    def test_pede_login(self):
        for url in (self.url, self.analise):
            with self.subTest(url):
                self.assertRedirects(self.client.get(url), f"{reverse('account_login')}?next={url}",
                                     fetch_redirect_response=False)

    def test_so_a_equipe_da_loja(self):
        self.client.force_login(self.mestre)  # organiza mesas, mas não é da equipe
        for url in (self.url, self.analise):
            with self.subTest(url):
                self.assertContains(self.client.get(url), 'Este painel é só para a equipe da loja.', status_code=403)

    def test_equipe_ve_os_numeros_e_as_mesas_de_hoje(self):
        self.client.force_login(self.equipe)
        resposta = self.client.get(self.url)
        self.assertContains(resposta, 'Últimas 4 semanas')
        self.assertContains(resposta, 'Em horas de mesa')
        self.assertContains(resposta, 'R$\u00a00')
        # Próximos 7 dias: três números grandes.
        for rotulo, numero in (('Mesas', 2), ('Inscritos', 2), ('Na espera', 0)):
            self.assertContains(resposta, f'<div class="indicador"><dt>{rotulo}</dt><dd><span class="indicador-valor">'
                                          f'{numero}</span></dd></div>', html=True)
        self.assertContains(resposta, f'href="{self.analise}">Ver a análise completa</a>')
        self.assertNotContains(resposta, 'class="variacao')  # sem o período anterior, sem setas

    def test_mesa_que_precisa_de_gente_tem_o_botao_de_divulgar(self):
        self.client.force_login(self.equipe)
        inicio = timezone.now() + timedelta(days=2)
        mesa = Mesa.objects.create(loja=self.loja, organizador=self.mestre, jogo=Jogo.objects.first(), titulo='Quase vazia',
                                   inicio=inicio, fim=inicio + timedelta(hours=3), vagas=4)
        resposta = self.client.get(self.url)
        self.assertContains(resposta, 'Precisam de gente')
        self.assertContains(resposta, '0 de 4 vagas ocupadas')
        item = next(item for item in resposta.context['para_divulgar'] if item['mesa'] == mesa)
        self.assertTrue(item['link'].startswith('https://wa.me/?text=Bora%20jogar'))
        self.assertIn(f'%2Fm%2F{mesa.pk}%2F', item['link'])
        Mesa.objects.update(status=Mesa.Status.CANCELADA)
        self.assertNotContains(self.client.get(self.url), 'Precisam de gente')

    def test_a_linha_em_reais_segue_a_cobranca_da_loja(self):
        self.client.force_login(self.equipe)
        Loja.objects.filter(pk=self.loja.pk).update(modelo_cobranca=Loja.ModeloCobranca.ENTRADA, preco_entrada=Decimal('15'))
        self.assertContains(self.client.get(self.url), 'Em entradas')
        Loja.objects.filter(pk=self.loja.pk).update(modelo_cobranca=Loja.ModeloCobranca.CONSUMO)
        resposta = self.client.get(self.url)
        self.assertContains(resposta, 'Tempo na loja')
        self.assertNotContains(resposta, 'R$')

    def mesa_sem_checkin(self, titulo, dias=1):
        fim = timezone.now() - timedelta(days=dias)
        mesa = Mesa.objects.create(loja=self.loja, jogo=self.catan, organizador=self.mestre, vagas=3, titulo=titulo,
                                   inicio=fim - timedelta(hours=3), fim=fim)
        Inscricao.objects.create(mesa=mesa, usuario=get_user_model().objects.get(username='j0'),
                                 status=Inscricao.Status.CONFIRMADO)
        return mesa

    def test_avisa_no_alto_quando_ninguem_fez_checkin(self):
        self.client.force_login(self.equipe)
        self.assertNotContains(self.client.get(self.url), 'Ninguém fez check-in')
        mesa = self.mesa_sem_checkin('Ontem à tarde')
        resposta = self.client.get(self.url)
        self.assertContains(resposta, 'Ninguém fez check-in')
        self.assertContains(resposta, f'href="{mesa.get_absolute_url()}"')
        self.assertContains(resposta, '1 com lugar')
        self.assertNotContains(resposta, 'Ana')  # nunca diz quem faltou
        html = resposta.content.decode()
        self.assertLess(html.index('Ninguém fez check-in'), html.index('Próximos 7 dias'))

    def test_com_muitas_sem_checkin_mostra_3_e_leva_para_a_lista_aberta(self):
        for dias in (1, 2, 3, 4):
            self.mesa_sem_checkin(f'Mesa de {dias} dias', dias)
        self.client.force_login(self.equipe)
        resposta = self.client.get(self.url)
        self.assertContains(resposta, 'com lugar</span>', count=3)
        self.assertContains(resposta, f'href="{self.analise}?ver=jogos#titulo-recentes">Ver as 4 mesas</a>')
        self.assertContains(self.client.get(self.analise, {'ver': 'jogos'}), '<details class="mais-mesas" open>', count=1)

    def test_o_painel_nao_tem_periodo_e_o_endereco_antigo_abre(self):
        self.client.force_login(self.equipe)
        for semanas in ('1', '12'):
            resposta = self.client.get(self.url, {'semanas': semanas})
            self.assertContains(resposta, 'Últimas 4 semanas')
            self.assertNotContains(resposta, 'class="filtro')

    def test_analise_escolhe_o_assunto_e_o_periodo(self):
        self.client.force_login(self.equipe)
        resposta = self.client.get(self.analise)
        self.assertContains(resposta, 'aria-current="page">Pessoas</a>')
        self.assertContains(resposta, 'aria-current="page">4 semanas</a>')
        self.assertContains(resposta, 'Quem traz público')
        resposta = self.client.get(self.analise, {'ver': 'jogos', 'semanas': '12'})
        self.assertContains(resposta, 'aria-current="page">Jogos e mesas</a>')
        self.assertContains(resposta, 'aria-current="page">12 semanas</a>')
        self.assertNotContains(resposta, 'Quem traz público')
        # A aba guarda o período, e o período guarda a aba. 4 semanas é o de sempre: fica fora do endereço.
        self.assertContains(resposta, f'href="{self.analise}?ver=horarios&amp;semanas=12"')
        self.assertContains(resposta, f'hx-get="{self.analise}?ver=jogos"')
        self.assertContains(resposta, f'hx-get="{self.analise}?ver=jogos&amp;semanas=1"')
        # Endereço inventado: o de sempre.
        resposta = self.client.get(self.analise, {'ver': 'nada', 'semanas': '30'})
        self.assertContains(resposta, 'aria-current="page">Pessoas</a>')
        self.assertContains(resposta, 'aria-current="page">4 semanas</a>')

    def test_analise_sem_mesas(self):
        self.client.force_login(self.equipe)
        for ver, texto in (('pessoas', 'Nenhuma mesa realizada nas últimas 4 semanas.'),
                           ('jogos', 'Nenhuma mesa acabou no período.'),
                           ('horarios', 'Ainda não há mesas realizadas nas últimas 4 semanas.')):
            with self.subTest(ver):
                self.assertContains(self.client.get(self.analise, {'ver': ver}), texto)

    def test_htmx_recebe_so_o_bloco_do_periodo(self):
        self.client.force_login(self.equipe)
        resposta = self.client.get(self.analise, {'semanas': '12'}, headers={'HX-Request': 'true'})
        assert_pedaco(self, resposta, '<div id="periodo" class="periodo">')
        self.assertContains(resposta, 'aria-current="page">12 semanas</a>')
        self.assertContains(resposta, 'ver=jogos&amp;semanas=12')  # as abas acompanham o período
        self.assertNotContains(resposta, '<html')
        self.assertIn('HX-Request', resposta['Vary'])

    def test_organizadores_com_quem_trouxeram(self):
        ontem = timezone.now() - timedelta(days=1)
        mesa = Mesa.objects.create(loja=self.loja, jogo=self.catan, organizador=self.mestre, vagas=3,
                                   titulo='Catan de ontem', inicio=ontem - timedelta(hours=3), fim=ontem)
        Inscricao.objects.create(mesa=mesa, usuario=get_user_model().objects.get(username='j0'),
                                 status=Inscricao.Status.CONFIRMADO, checkin_em=mesa.inicio)
        self.client.force_login(self.equipe)
        resposta = self.client.get(self.analise)
        self.assertContains(resposta, '<span class="ranking-nome">Bruno A.</span>', html=True)
        # O número da barra é quem ele trouxe; o leitor de tela ouve também quantas eram novas.
        self.assertContains(resposta, '<span class="ranking-numero">1<span class="visually-hidden"> pessoa, 1 nova'
                                      '</span></span>', html=True)
        self.assertContains(resposta, '<span class="parte-principal" style="flex-grow: 1"></span>', html=True)
        self.assertNotContains(resposta, 'class="parte-contexto"')  # ninguém que já tinha vindo
        # O resto fica na tabela fechada: novas, mesas, horas e valor.
        self.assertContains(resposta, '<summary>Mesas, horas e valor</summary>', html=True)
        self.assertContains(resposta, '<tr><th scope="row">Bruno A.</th><td>1</td><td>1</td><td>3h</td><td>R$\u00a060</td></tr>',
                            html=True)
        # Por entrada, o valor é da pessoa, e não de quem organiza: sem a coluna.
        Loja.objects.filter(pk=self.loja.pk).update(modelo_cobranca=Loja.ModeloCobranca.ENTRADA, preco_entrada=Decimal('15'))
        resposta = self.client.get(self.analise)
        self.assertContains(resposta, '<summary>Mesas e horas</summary>', html=True)
        self.assertNotContains(resposta, 'R$')

    def test_jogos_com_os_sinais_de_gargalo(self):
        ontem = timezone.now() - timedelta(days=1)
        j0, j1 = get_user_model().objects.filter(username__in=['j0', 'j1']).order_by('username')
        mesa = Mesa.objects.create(loja=self.loja, jogo=self.catan, organizador=self.mestre, vagas=1,
                                   titulo='Catan de ontem', inicio=ontem - timedelta(hours=3), fim=ontem)
        Inscricao.objects.create(mesa=mesa, usuario=j0, status=Inscricao.Status.CONFIRMADO, checkin_em=mesa.inicio)
        Inscricao.objects.create(mesa=mesa, usuario=j1, status=Inscricao.Status.ESPERA)
        self.client.force_login(self.equipe)
        resposta = self.client.get(self.analise, {'ver': 'jogos'})
        self.assertContains(resposta, '<span class="situacao situacao-fila">1 de fora</span>', html=True)
        # Pessoas, mesas, quem jogou 3 vezes ou mais e quem ficou de fora.
        self.assertContains(resposta, '<tr><th scope="row">Catan</th><td>2</td><td>1</td><td>0</td><td>1</td></tr>', html=True)

    def test_aviso_de_mesas_do_mesmo_jogo_ao_mesmo_tempo(self):
        outro = get_user_model().objects.create(username='outro')
        Mesa.objects.create(loja=self.loja, jogo=self.catan, organizador=outro, vagas=3, titulo='Outro Catan',
                            inicio=self.mesa_catan.inicio, fim=self.mesa_catan.fim)
        self.client.force_login(self.equipe)
        self.assertContains(self.client.get(self.url), 'Confira se há 2 exemplares livres.')

    def test_clientes_mais_frequentes_pelo_nome_publico(self):
        ana = get_user_model().objects.get(username='j0')
        for dias in (1, 2):
            fim = timezone.now() - timedelta(days=dias)
            mesa = Mesa.objects.create(loja=self.loja, jogo=self.catan, organizador=self.mestre, vagas=3,
                                       titulo='Catan', inicio=fim - timedelta(hours=3), fim=fim)
            Inscricao.objects.create(mesa=mesa, usuario=ana, status=Inscricao.Status.CONFIRMADO, checkin_em=mesa.inicio)
        self.client.force_login(self.equipe)
        resposta = self.client.get(self.analise)
        self.assertContains(resposta, 'Clientes mais frequentes')
        self.assertContains(resposta, '<span class="ranking-nome">Ana S.</span>', html=True)
        self.assertContains(resposta, '<span aria-hidden="true">dias</span>', html=True)  # em cima dos números
        self.assertNotContains(resposta, 'só organizou')  # a regra vale, mas a tela não explica
        self.assertNotContains(resposta, 'Ana Silva')

    def test_demanda_com_as_mesas_com_fila(self):
        ontem = timezone.now() - timedelta(days=1)
        j0, j1 = get_user_model().objects.filter(username__in=['j0', 'j1']).order_by('username')
        mesa = Mesa.objects.create(loja=self.loja, jogo=self.catan, organizador=self.mestre, vagas=1,
                                   titulo='Catan lotado', inicio=ontem - timedelta(hours=3), fim=ontem)
        Inscricao.objects.create(mesa=mesa, usuario=j0, status=Inscricao.Status.CONFIRMADO, checkin_em=mesa.inicio)
        Inscricao.objects.create(mesa=mesa, usuario=j1, status=Inscricao.Status.ESPERA)
        self.client.force_login(self.equipe)
        resposta = self.client.get(self.analise, {'ver': 'jogos'})
        self.assertContains(resposta, '1 de 1')
        self.assertContains(resposta, 'vagas preenchidas')
        # As listas ficam fechadas: quem quiser ver as mesas abre.
        self.assertContains(resposta, '<summary>Mesas com fila <span class="contagem">1</span></summary>', html=True)
        self.assertNotContains(resposta, 'Mesas com vagas sobrando')
        self.assertNotContains(resposta, 'e mais')

    def test_a_contagem_e_de_todas_as_mesas_e_nao_so_das_listadas(self):
        j0, j1 = get_user_model().objects.filter(username__in=['j0', 'j1']).order_by('username')
        for dias in range(1, 7):  # 6 mesas com fila: a lista mostra 5
            fim = timezone.now() - timedelta(days=dias)
            mesa = Mesa.objects.create(loja=self.loja, jogo=self.catan, organizador=self.mestre, vagas=1,
                                       titulo='Catan lotado', inicio=fim - timedelta(hours=3), fim=fim)
            Inscricao.objects.create(mesa=mesa, usuario=j0, status=Inscricao.Status.CONFIRMADO, checkin_em=mesa.inicio)
            Inscricao.objects.create(mesa=mesa, usuario=j1, status=Inscricao.Status.ESPERA)
        self.client.force_login(self.equipe)
        resposta = self.client.get(self.analise, {'ver': 'jogos'})
        self.assertContains(resposta, '<summary>Mesas com fila <span class="contagem">6</span></summary>', html=True)
        self.assertContains(resposta, '<li class="nota mais-mesas-resto">e mais 1 mesa</li>', html=True)

    def test_grafico_das_8_semanas(self):
        self.client.force_login(self.equipe)
        horarios = {'ver': 'horarios'}
        for resposta in (self.client.get(self.url), self.client.get(self.analise, horarios)):
            self.assertNotContains(resposta, 'class="colunas"')  # sem mesa realizada, seria um espaço vazio
        self.mesa_sem_checkin('Ontem').inscricoes.update(checkin_em=timezone.now() - timedelta(days=1, hours=3))
        for resposta in (self.client.get(self.url), self.client.get(self.analise, horarios)):
            self.assertContains(resposta, 'class="coluna-dica"', count=8)
            self.assertContains(resposta, 'coluna-destaque', count=4)  # as 4 semanas do período
        self.assertContains(resposta, 'Ver em tabela')
        resposta = self.client.get(self.analise, {**horarios, 'semanas': '12'}, headers={'HX-Request': 'true'})
        self.assertContains(resposta, 'coluna-destaque', count=8)  # todas entram no período

    def test_destaques_no_topo_do_periodo(self):
        ontem = timezone.now() - timedelta(days=1)
        mesa = Mesa.objects.create(loja=self.loja, jogo=self.catan, organizador=self.mestre, vagas=3,
                                   titulo='Catan de ontem', inicio=ontem - timedelta(hours=3), fim=ontem)
        Inscricao.objects.create(mesa=mesa, usuario=get_user_model().objects.get(username='j0'),
                                 status=Inscricao.Status.CONFIRMADO, checkin_em=mesa.inicio)
        self.client.force_login(self.equipe)
        resposta = self.client.get(self.url)
        self.assertContains(resposta, '<li class="destaque destaque-bom"><span class="destaque-numero">1</span>'
                                      '<span class="destaque-texto">pessoa nova nas mesas de Bruno A.</span></li>',
                                      html=True)

    def test_mapa_de_calor(self):
        # No mesmo dia da semana e hora, nas 3 últimas semanas: uma célula do mapa.
        j0 = get_user_model().objects.get(username='j0')
        for semanas in (1, 2, 3):
            inicio = timezone.now() - timedelta(weeks=semanas, hours=1)
            mesa = Mesa.objects.create(loja=self.loja, jogo=self.catan, organizador=self.mestre, vagas=3,
                                       titulo='Catan', inicio=inicio, fim=inicio + timedelta(hours=3))
            Inscricao.objects.create(mesa=mesa, usuario=j0, status=Inscricao.Status.CONFIRMADO, checkin_em=mesa.inicio)
        self.client.force_login(self.equipe)
        resposta = self.client.get(self.analise, {'ver': 'horarios', 'semanas': '1'})
        self.assertContains(resposta, '<table class="mapa">')
        self.assertContains(resposta, '<th scope="row">Seg</th>', html=True)
        self.assertContains(resposta, '<td class="calor-4">2</td>', html=True)  # 2 pessoas em cada uma das 3 semanas
        self.assertContains(resposta, '<span>últimas 4 semanas</span>', html=True)  # em 7 dias, o mapa olha 4 semanas

    def test_seta_da_variacao_nas_4_semanas(self):
        j0 = get_user_model().objects.get(username='j0')
        for semanas in (1, 5, 8):  # 1 mesa nas 4 semanas, 2 nas 4 antes
            fim = timezone.now() - timedelta(weeks=semanas) + timedelta(hours=1)
            mesa = Mesa.objects.create(loja=self.loja, jogo=self.catan, organizador=self.mestre, vagas=3,
                                       titulo='Catan', inicio=fim - timedelta(hours=3), fim=fim)
            Inscricao.objects.create(mesa=mesa, usuario=j0, status=Inscricao.Status.CONFIRMADO, checkin_em=mesa.inicio)
        self.client.force_login(self.equipe)
        self.assertContains(self.client.get(self.url), '<span class="visually-hidden">caiu</span> 50%')

    def test_sem_destaques_sem_a_lista(self):
        self.client.force_login(self.equipe)
        self.assertNotContains(self.client.get(self.url), 'class="destaques"')

    def test_link_do_painel_na_agenda_so_para_a_equipe(self):
        link = f'href="{self.url}">Painel da loja</a>'
        self.assertNotContains(self.client.get(self.url_loja()), link)
        self.client.force_login(self.equipe)
        self.assertContains(self.client.get(self.url_loja()), link)


class PaginasDeErroTests(TestCase):
    """O que aparece no lugar do texto em inglês do Django (em produção, com DEBUG=False)."""

    def test_endereco_que_nao_existe(self):
        resposta = self.client.get('/nao-existe/')
        self.assertContains(resposta, 'Página não encontrada', status_code=404)
        self.assertContains(resposta, 'Vai Rolar', status_code=404)

    def test_erro_interno_nao_depende_do_banco_nem_do_css(self):
        with self.assertNumQueries(0):
            resposta = server_error(RequestFactory().get('/'))
        self.assertContains(resposta, 'Algo deu errado', status_code=500)
        self.assertNotContains(resposta, '/static/', status_code=500)

    def test_formulario_de_uma_pagina_velha_volta_para_a_pagina_dela(self):
        # O login trocado em outra aba vence o código de segurança (CSRF) da página aberta antes.
        cliente = Client(enforce_csrf_checks=True)
        for endereco, volta in (('/m/12/entrar/', '/m/12/'), (reverse('mesas:criar_mesa'), reverse('mesas:criar_mesa'))):
            with self.subTest(endereco):
                resposta = cliente.post(endereco)
                self.assertContains(resposta, 'Esta página está desatualizada', status_code=403)
                self.assertContains(resposta, f'href="{volta}">Atualizar</a>', status_code=403)

    def test_toda_pagina_tem_a_faixa_de_falha_escondida(self):
        # Quem mostra é o static/js/envio.js: sem internet, erro do site ou página desatualizada.
        resposta = self.client.get(reverse('mesas:home'))
        self.assertContains(resposta, '<div class="falha" data-falha role="alert">', count=1)
        for tipo in ('rede', 'site', 'pagina'):
            self.assertContains(resposta, f'<p data-tipo="{tipo}" hidden>', count=1)
        self.assertContains(resposta, 'js/envio.js')


class PorNaAgendaTests(LojaTestCase):
    """O botão abre o Google Agenda preenchido, só para quem tem lugar."""

    BOTAO = 'Adicionar na agenda'

    def setUp(self):
        self.mesa = self.criar_mesa(as_(19), as_(22, 30), confirmados=1, espera=1, vagas=1, titulo='A torre')

    def pagina(self, pessoa=None, agora=ANTES):
        if pessoa:
            self.client.force_login(pessoa)
        with mock.patch('django.utils.timezone.now', return_value=agora):
            return self.client.get(self.mesa.get_absolute_url())

    def test_o_evento_vai_preenchido(self):
        link = self.pagina(self.jogadores[0]).context['link_agenda']
        endereco, _, dados = link.partition('?')
        self.assertEqual(endereco, 'https://calendar.google.com/calendar/render')
        self.assertEqual(dict(parse_qsl(dados)), {
            'action': 'TEMPLATE', 'text': 'Tormenta20: A torre',
            'dates': '20261210T220000Z/20261211T013000Z',  # 19h às 22h30 em São Paulo
            'location': 'Dalaran, Rua, Joinville',
            'details': f'Antes de sair, confira se a mesa continua marcada: http://testserver/m/{self.mesa.pk}/',
        })

    def test_so_para_quem_tem_lugar(self):
        self.assertNotContains(self.pagina(), self.BOTAO)
        self.assertContains(self.pagina(self.mestre), self.BOTAO)
        self.assertContains(self.pagina(self.jogadores[0]), self.BOTAO)
        self.assertNotContains(self.pagina(self.jogadores[1]), self.BOTAO)  # na espera
        self.assertNotContains(self.pagina(self.jogadores[5]), self.BOTAO)  # fora da mesa

    def test_some_com_o_checkin_aberto_e_na_cancelada(self):
        self.assertContains(self.pagina(self.jogadores[0], agora=as_(18, 29)), self.BOTAO)
        self.assertNotContains(self.pagina(self.jogadores[0], agora=as_(18, 30)), self.BOTAO)
        self.mesa.status = self.mesa.Status.CANCELADA
        self.mesa.save()
        self.assertNotContains(self.pagina(self.jogadores[0]), self.BOTAO)
