"""O preço por pessoa nas páginas: ele muda quando alguém entra ou sai (decisão de 2026-12-23).

Quem está de fora vê o que vai pagar se entrar; quem está na mesa, o que paga com
quem está nela. A conta em si está em test_custo.py.

A mesa dos exemplos é a Tormenta da demo: das 19h às 22h, R$ 60, com 4 vagas. Nela
estão o Bruno, que organiza e também paga, a Ana e o João.
"""

import re
from datetime import timedelta
from decimal import Decimal
from html import unescape
from urllib.parse import unquote

from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from mesas import services
from mesas.models import EventoLoja, Inscricao, Loja, Mesa

from .test_paginas import HTMX, PaginasTestCase, amanha_as


def custo_em(resposta):
    """O que está escrito em "Custo": o valor e a frase embaixo dele."""
    valor, frase = re.search(r'<span class="preco">(.*?)</span>\s*<span class="nota">(.*?)</span>',
                             resposta.content.decode(), re.S).groups()
    return unescape(valor).replace('\u00a0', ' '), frase


class PrecoTestCase(PaginasTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        User = get_user_model()
        cls.ana, cls.joao = User.objects.get(username='j0'), User.objects.get(username='j1')
        cls.caio = User.objects.create(username='caio', first_name='Caio')
        cls.duda = User.objects.create(username='duda', first_name='Duda')
        Mesa.objects.filter(pk=cls.mesa.pk).update(fim=amanha_as(22))

    def navegador(self, pessoa=None):
        cliente = Client()
        if pessoa:
            cliente.force_login(pessoa)
        return cliente

    def preco(self, pessoa=None, mesa=None):
        """O que esta pessoa lê na página da mesa. Sem pessoa: quem abriu o link sem entrar no site."""
        return custo_em(self.navegador(pessoa).get((mesa or self.mesa).get_absolute_url()))

    def url(self, nome):
        return reverse(f'mesas:{nome}', kwargs={'pk': self.mesa.pk})

    def mudar(self, comeca_em=None, **campos):
        if comeca_em is not None:
            inicio = timezone.now() + comeca_em
            campos |= {'inicio': inicio, 'fim': inicio + timedelta(hours=3)}
        Mesa.objects.filter(pk=self.mesa.pk).update(**campos)
        self.mesa.refresh_from_db()

    def encher_a_loja(self):
        """Um evento ocupa os lugares que sobram: a mesa tem vaga, e a loja não."""
        livres = services.lugares_livres(self.loja, self.mesa.inicio, self.mesa.fim)
        EventoLoja.objects.create(loja=self.loja, titulo='Torneio', inicio=self.mesa.inicio, fim=self.mesa.fim, lugares=livres)


class PrecoNaPaginaDaMesaTests(PrecoTestCase):
    def test_de_fora_e_o_que_vai_pagar_e_na_mesa_o_que_paga_agora(self):
        self.assertEqual(self.preco(), ('R$ 15', 'se você entrar'))            # sem login: 60 ÷ 4
        self.assertEqual(self.preco(self.caio), ('R$ 15', 'se você entrar'))
        self.assertEqual(self.preco(self.ana), ('R$ 20', 'para cada um dos 3'))  # 60 ÷ 3
        self.assertEqual(self.preco(self.mestre), ('R$ 20', 'para cada um dos 3'))

    def test_acompanha_quem_entra_e_quem_sai(self):
        caio = self.navegador(self.caio)
        # Entra pagando o que viu antes de entrar.
        self.assertEqual(custo_em(caio.post(self.url('entrar'), headers=HTMX)), ('R$ 15', 'para cada um dos 4'))
        services.entrar_na_mesa(self.mesa, self.duda)
        self.assertEqual(self.preco(self.caio), ('R$ 12', 'para cada um dos 5'))
        services.sair_da_mesa(self.mesa, self.duda)
        services.sair_da_mesa(self.mesa, self.ana)
        self.assertEqual(self.preco(self.caio), ('R$ 20', 'para cada um dos 3'))
        # Saiu: ficam o Bruno e o João, e de fora o preço conta com ele de volta.
        self.assertEqual(custo_em(caio.post(self.url('sair'), headers=HTMX)), ('R$ 20', 'se você entrar'))

    def test_mesa_nova_so_com_quem_organiza(self):
        nova = Mesa.objects.create(loja=self.loja, jogo=self.tormenta, organizador=self.mestre, vagas=4, titulo='Nova',
                                   inicio=amanha_as(14), fim=amanha_as(17))
        self.assertEqual(self.preco(self.mestre, nova), ('R$ 60', 'só você na mesa'))
        self.assertEqual(self.preco(self.caio, nova), ('R$ 30', 'se você entrar'))

    def test_lotada_quem_espera_ve_o_preco_de_quem_ocupar_o_lugar(self):
        self.mudar(vagas=2)
        services.entrar_na_mesa(self.mesa, self.duda)  # vai para a lista de espera
        self.assertEqual(self.preco(self.caio), ('R$ 20', 'se você entrar'))
        self.assertEqual(self.preco(self.duda), ('R$ 20', 'se você entrar'))
        self.assertEqual(self.preco(self.ana), ('R$ 20', 'para cada um dos 3'))

    def test_quando_ninguem_mais_entra_e_a_conta_de_quem_esta_nela(self):
        for quando, comeca_em in (('acontecendo', timedelta(hours=-1)), ('já aconteceu', timedelta(hours=-5))):
            with self.subTest(quando):
                self.mudar(comeca_em=comeca_em)
                self.assertEqual(self.preco(self.caio), ('R$ 20', 'por pessoa'))
                self.assertEqual(self.preco(self.ana), ('R$ 20', 'para cada um dos 3'))

    def test_com_a_lista_de_espera_fechada_nao_diz_se_voce_entrar(self):
        self.mudar(comeca_em=timedelta(minutes=20))
        self.assertEqual(self.preco(self.caio), ('R$ 15', 'se você entrar'))  # com vaga, entra até o início
        self.encher_a_loja()
        self.assertEqual(self.preco(self.caio), ('R$ 20', 'por pessoa'))
        Inscricao.objects.create(mesa=self.mesa, usuario=self.duda, status=Inscricao.Status.ESPERA)
        self.assertEqual(self.preco(self.duda), ('R$ 20', 'por pessoa'))

    def test_cancelada_nao_convida_nem_cobra_de_ninguem(self):
        self.mudar(vagas=2, status=Mesa.Status.CANCELADA)
        Inscricao.objects.create(mesa=self.mesa, usuario=self.duda, status=Inscricao.Status.ESPERA)
        for pessoa in (None, self.caio, self.ana, self.mestre, self.duda):
            self.assertEqual(self.preco(pessoa), ('R$ 20', 'por pessoa'))

    def test_entrada_e_consumo_nao_dependem_de_quem_esta_na_mesa(self):
        Loja.objects.update(modelo_cobranca=Loja.ModeloCobranca.ENTRADA, preco_entrada=Decimal('15'))
        for pessoa in (None, self.ana):
            self.assertEqual(self.preco(pessoa), ('R$ 15', 'de entrada, vale o dia todo'))
        Loja.objects.update(modelo_cobranca=Loja.ModeloCobranca.CONSUMO)
        for pessoa in (None, self.ana):
            self.assertEqual(self.preco(pessoa), ('Sem taxa', 'de mesa: só o consumo no local'))


class MesmoPrecoEmTodoLugarTests(PrecoTestCase):
    """A agenda, a página da mesa e Minhas mesas dizem o mesmo preço à mesma pessoa."""

    def conferir(self, quando, espera=False):
        if espera:
            Inscricao.objects.create(mesa=self.mesa, usuario=self.duda, status=Inscricao.Status.ESPERA)
        for nome, pessoa in {'sem login': None, 'de fora': self.caio, 'confirmada': self.ana,
                             'organiza': self.mestre, 'na espera': self.duda if espera else None}.items():
            cliente = self.navegador(pessoa)
            na_mesa = cliente.get(self.mesa.get_absolute_url()).context['custo']
            agenda = cliente.get(self.url_loja()).context['agenda']
            na_agenda, = [item.custo for dia in agenda for item in dia.itens if item.mesa == self.mesa]
            self.assertEqual(na_agenda, na_mesa, (quando, nome))
            if pessoa in (self.ana, self.mestre) or (espera and pessoa == self.duda):
                proximas = cliente.get(reverse('mesas:minhas_mesas')).context['proximas']
                em_minhas_mesas, = [item.custo for item in proximas if item.mesa == self.mesa]
                self.assertEqual(em_minhas_mesas, na_mesa, (quando, nome))

    def test_com_vaga(self):
        self.conferir('com vaga')

    def test_lotada(self):
        self.mudar(vagas=2)
        self.conferir('lotada', espera=True)

    def test_loja_cheia(self):
        self.encher_a_loja()
        self.conferir('loja cheia', espera=True)

    def test_a_20_minutos_do_inicio(self):
        self.mudar(comeca_em=timedelta(minutes=20))
        self.conferir('20 min antes, com vaga')
        self.encher_a_loja()
        self.conferir('20 min antes, loja cheia', espera=True)

    def test_acontecendo(self):
        self.mudar(comeca_em=timedelta(hours=-1))
        self.conferir('acontecendo', espera=True)

    def test_cancelada_em_minhas_mesas(self):
        self.mudar(status=Mesa.Status.CANCELADA)
        Inscricao.objects.create(mesa=self.mesa, usuario=self.duda, status=Inscricao.Status.ESPERA)
        for pessoa in (self.ana, self.mestre, self.duda):
            cliente = self.navegador(pessoa)
            item, = [i for i in cliente.get(reverse('mesas:minhas_mesas')).context['proximas'] if i.mesa == self.mesa]
            self.assertEqual(item.custo, cliente.get(self.mesa.get_absolute_url()).context['custo'], pessoa)

    def test_o_cartao_mostra_o_preco_de_quem_olha(self):
        def cartao(pessoa, url):
            html = self.navegador(pessoa).get(url).content.decode()
            return re.search(r'one-shot para iniciantes</span>.*?cartao-preco-moeda">R\$</span> ([\d,]+)</span>', html, re.S)[1]
        self.assertEqual(cartao(None, self.url_loja()), '15')
        self.assertEqual(cartao(self.ana, self.url_loja()), '20')
        self.assertEqual(cartao(self.ana, reverse('mesas:minhas_mesas')), '20')


class PrecoNoConviteTests(PrecoTestCase):
    def test_a_mensagem_e_a_previa_levam_o_preco_de_quem_recebe(self):
        # A Ana paga R$ 20 agora, mas quem ela chamar vai pagar R$ 15.
        contexto = self.navegador(self.ana).get(self.mesa.get_absolute_url()).context
        self.assertIn('2 vagas · R$\u00a015 por pessoa', unquote(contexto['link_whatsapp']))
        self.assertTrue(contexto['previa']['descricao'].endswith('2 vagas · R$\u00a015 por pessoa'))
