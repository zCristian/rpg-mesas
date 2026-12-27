"""O acervo da loja: procurar, criar mesa com um jogo dela ou seu, e o que a equipe muda.

Cenário: Catan (3 a 4 pessoas, 1h30, 2 cópias), Azul (2 a 4, 45 min, 1 cópia), Marte
(1 a 5, 2h, difícil), Dixit fora da estante e Bruto, sem ficha. "Agora" é 10/12/2026 às 9h.
"""

import json
import tempfile
from datetime import timedelta
from io import StringIO
from pathlib import Path
from unittest import mock

from django.core.management import CommandError, call_command
from django.urls import reverse

from mesas import acervo
from mesas.models import Inscricao, Jogo, JogoDaLoja, LojaMembro, Mesa

from .base import LojaTestCase, as_, assert_pedaco

HTMX = {'HX-Request': 'true'}
CEDO = as_(9)


class AcervoTestCase(LojaTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.dono = cls.jogadores[11]
        LojaMembro.objects.create(loja=cls.loja, usuario=cls.dono, papel=LojaMembro.Papel.DONO)
        D = JogoDaLoja.Dificuldade
        cls.itens = {}
        for nome, copias, de, ate, minutos, dificuldade in [
            ('Catan', 2, 3, 4, 90, D.MEDIO_LEVE), ('Azul', 1, 2, 4, 45, D.LEVE), ('Marte', 1, 1, 5, 120, D.MEDIO_PESADO),
            ('Dixit', 1, 3, 6, 30, D.LEVE), ('Bruto', 1, None, None, None, ''),
        ]:
            cls.itens[nome] = acervo.por_no_acervo(
                cls.loja, nome, copias, pessoas_de=de, pessoas_ate=ate, minutos=minutos, dificuldade=dificuldade)
        JogoDaLoja.objects.filter(pk=cls.itens['Dixit'].pk).update(na_estante=False)

    def setUp(self):
        relogio = mock.patch('django.utils.timezone.now', return_value=CEDO)
        relogio.start()
        self.addCleanup(relogio.stop)

    def url(self, nome, **extra):
        return reverse(f'mesas:{nome}', kwargs={'slug': 'dalaran', **extra})

    def nomes(self, **filtros):
        return [jogo.item.jogo.nome for jogo in acervo.procurar(self.loja, agora=CEDO, **filtros)]


class ProcurarTests(AcervoTestCase):
    def test_fora_da_estante_nao_aparece(self):
        self.assertEqual(self.nomes(), ['Azul', 'Bruto', 'Catan', 'Marte'])

    def test_quantas_pessoas(self):
        self.assertEqual(self.nomes(pessoas=2), ['Azul', 'Marte'])
        self.assertEqual(self.nomes(pessoas=4), ['Azul', 'Catan', 'Marte'])
        self.assertEqual(self.nomes(pessoas=5), ['Marte'])
        self.assertEqual(self.nomes(pessoas=6, ou_mais=True), [])

    def test_seis_ou_mais_aceita_o_jogo_que_comeca_em_mais(self):
        acervo.por_no_acervo(self.loja, 'Festa', pessoas_de=8, pessoas_ate=16)
        self.assertEqual(self.nomes(pessoas=6, ou_mais=True), ['Festa'])
        self.assertEqual(self.nomes(pessoas=6), [])

    def test_tempo_e_dificuldade_deixam_de_fora_quem_nao_diz(self):
        self.assertEqual(self.nomes(minutos=60), ['Azul'])
        self.assertEqual(self.nomes(minutos=90), ['Azul', 'Catan'])
        self.assertEqual(self.nomes(facil=True), ['Azul', 'Catan'])

    def test_busca_sem_acento_nem_maiuscula(self):
        acervo.por_no_acervo(self.loja, 'Café Express')
        self.assertEqual(self.nomes(busca='CAFE ex'), ['Café Express'])

    def test_a_ficha_e_a_proxima_mesa(self):
        self.criar_mesa(as_(19), as_(22), jogo=self.catan)
        self.criar_mesa(as_(14), as_(16), jogo=self.itens['Azul'].jogo, status=Mesa.Status.CANCELADA)
        azul, _, catan, _ = acervo.procurar(self.loja, agora=CEDO)
        self.assertEqual((catan.ficha, catan.mesa), ('3 a 4 pessoas · 1h30', 'Mesa hoje'))
        self.assertEqual(azul.mesa, '')

    def test_sem_limite_de_pessoas(self):
        acervo.por_no_acervo(self.loja, 'Perfil', pessoas_de=2, pessoas_ate=99)
        self.assertEqual(acervo.procurar(self.loja, busca='perfil', agora=CEDO)[0].ficha, '2 ou mais pessoas')

    def test_as_consultas_nao_crescem_com_o_acervo(self):
        for n in range(20):
            acervo.por_no_acervo(self.loja, f'Jogo {n} da lista')
        with self.assertNumQueries(3):
            acervo.procurar(self.loja, agora=CEDO)


class MaisJogadosTests(AcervoTestCase):
    def aconteceu(self, nome, dias, veio=True, **campos):
        mesa = self.criar_mesa(as_(14) - timedelta(days=dias), as_(16) - timedelta(days=dias), jogo=self.itens[nome].jogo, **campos)
        inscricao = Inscricao.objects.create(mesa=mesa, usuario=self.jogadores[1], status=Inscricao.Status.CONFIRMADO)
        if veio:
            inscricao.checkin_em = mesa.inicio
            inscricao.save()
        return mesa

    def vezes(self):
        return {jogo.item.jogo.nome: jogo.vezes for jogo in acervo.procurar(self.loja, agora=CEDO) if jogo.vezes}

    def test_so_conta_mesa_que_aconteceu_nas_ultimas_4_semanas(self):
        self.aconteceu('Catan', 2)
        self.aconteceu('Catan', 9)
        self.aconteceu('Azul', 3)
        self.aconteceu('Azul', 5, veio=False)  # ninguém chegou
        self.aconteceu('Marte', 4, status=Mesa.Status.CANCELADA)
        self.aconteceu('Marte', 29)  # faz mais de 4 semanas
        self.criar_mesa(as_(19), as_(22), jogo=self.itens['Marte'].jogo)  # ainda vai acontecer
        self.assertEqual(self.vezes(), {'Catan': 2, 'Azul': 1})

    def test_mesa_com_varias_pessoas_conta_uma_vez(self):
        mesa = self.aconteceu('Catan', 2)
        outra = Inscricao.objects.create(mesa=mesa, usuario=self.jogadores[2], status=Inscricao.Status.CONFIRMADO)
        outra.checkin_em = mesa.inicio
        outra.save()
        self.assertEqual(self.vezes(), {'Catan': 1})

    def test_o_ranking_abre_a_lista_e_some_com_filtro(self):
        for nome, dias in [('Catan', 2), ('Marte', 3), ('Marte', 4)]:
            self.aconteceu(nome, dias)
        resposta = self.client.get(self.url('jogos_todos'))
        self.assertEqual([jogo.item.jogo.nome for jogo in resposta.context['mais_jogados']], ['Marte', 'Catan'])
        self.assertContains(resposta, 'Mais jogados')
        self.assertNotContains(self.client.get(self.url('jogos_todos'), {'busca': 'catan'}), 'Mais jogados')
        self.assertContains(self.client.get(self.url('jogo', jogo='marte')), 'Últimas 4 semanas')

    def test_sem_historico_nao_tem_ranking(self):
        self.assertNotContains(self.client.get(self.url('jogos_todos')), 'Mais jogados')

    def test_nas_perguntas_vem_quem_tem_mesa_e_depois_o_mais_jogado(self):
        self.aconteceu('Marte', 2)
        self.criar_mesa(as_(19), as_(22), jogo=self.catan)
        resposta = self.client.get(self.url('jogos'), {'pessoas': 4, 'tempo': '', 'comecando': 'nao'})
        self.assertEqual([jogo.item.jogo.nome for jogo in resposta.context['jogos']], ['Catan', 'Marte', 'Azul'])


class PaginasDoAcervoTests(AcervoTestCase):
    def test_as_perguntas_ja_abrem_com_jogos(self):
        resposta = self.client.get(self.url('jogos'))  # 4 pessoas, 2 horas, alguém começando
        self.assertContains(resposta, '2 jogos para vocês')
        self.assertContains(resposta, 'href="/l/dalaran/jogos/todos/"')

    def test_a_resposta_troca_so_o_resultado(self):
        resposta = self.client.get(self.url('jogos'), {'pessoas': 5, 'tempo': '', 'comecando': 'nao'}, headers=HTMX)
        assert_pedaco(self, resposta, '<section id="resultado"')
        self.assertContains(resposta, '1 jogo para vocês')
        self.assertContains(resposta, 'Marte')

    def test_resposta_estranha_nao_quebra(self):
        for dados in ({'pessoas': 'x'}, {'pessoas': 0, 'tempo': '7'}, {'pessoas': ''}):
            with self.subTest(dados):
                self.assertEqual(self.client.get(self.url('jogos'), dados).status_code, 200)

    def test_mostra_dez_e_ver_mais(self):
        for n in range(12):
            acervo.por_no_acervo(self.loja, f'Jogo {n} da lista', pessoas_de=2, pessoas_ate=6, minutos=30, dificuldade='leve')
        dados = {'pessoas': 5, 'tempo': '60', 'comecando': 'sim'}
        self.assertContains(self.client.get(self.url('jogos'), dados), 'Ver mais 2')
        self.assertEqual(len(self.client.get(self.url('jogos'), dados | {'mais': 1}).context['jogos']), 12)

    def test_nao_esconde_um_jogo_so(self):
        for n in range(11):
            acervo.por_no_acervo(self.loja, f'Jogo {n} da lista', pessoas_de=2, pessoas_ate=6, minutos=30, dificuldade='leve')
        resposta = self.client.get(self.url('jogos'), {'pessoas': 5, 'tempo': '60', 'comecando': 'sim'})
        self.assertEqual(len(resposta.context['jogos']), 11)
        self.assertNotContains(resposta, 'Ver mais')

    def test_todos_com_filtro(self):
        self.assertContains(self.client.get(self.url('jogos_todos')), '4 jogos')
        resposta = self.client.get(self.url('jogos_todos'), {'hora': 'on', 'pessoas': '4'}, headers=HTMX)
        assert_pedaco(self, resposta, '<section id="resultado"')
        self.assertContains(resposta, '1 jogo')

    def test_a_pagina_de_um_jogo(self):
        mesa = self.criar_mesa(as_(19), as_(22), jogo=self.catan, titulo='Revanche')
        resposta = self.client.get(self.url('jogo', jogo='catan'))
        for texto in ('3 a 4', '1h30', 'Fácil de aprender', '2 cópias', mesa.get_absolute_url(), 'href="/criar-mesa/?loja=dalaran&amp;jogo=catan"'):
            self.assertContains(resposta, texto)

    def test_fora_da_estante_nao_oferece_criar_mesa(self):
        resposta = self.client.get(self.url('jogo', jogo='dixit'))
        self.assertContains(resposta, 'Fora da estante por enquanto')
        self.assertNotContains(resposta, 'Criar mesa com este jogo')

    def test_loja_sem_acervo_nao_tem_a_pagina_nem_o_botao(self):
        botao = 'href="/l/dalaran/jogos/">Jogos</a>'
        self.assertContains(self.client.get(self.loja.get_absolute_url()), botao)
        JogoDaLoja.objects.all().delete()
        self.assertNotContains(self.client.get(self.loja.get_absolute_url()), botao)
        self.assertEqual(self.client.get(self.url('jogos')).status_code, 404)


class CriarMesaComAcervoTests(AcervoTestCase):
    def setUp(self):
        super().setUp()
        self.jogadores[0].celular = '5547988887777'
        self.jogadores[0].save()
        self.client.force_login(self.jogadores[0])

    def dados(self, **mudar):
        return {'loja': self.loja.pk, 'de_quem': 'loja', 'jogo': 'catan', 'tipo': 'rpg', 'titulo': 'Noite', 'dia': '2026-12-11',
                'horario': '19:00', 'duracao': 180, 'vagas': 3, 'nivel': 'todos', 'descricao': ''} | mudar

    def criar(self, **mudar):
        return self.client.post(reverse('mesas:criar_mesa'), self.dados(**mudar))

    def test_vindo_da_pagina_do_jogo_ele_ja_esta_escrito(self):
        resposta = self.client.get(reverse('mesas:criar_mesa'), {'loja': 'dalaran', 'jogo': 'catan'})
        self.assertEqual(resposta.context['form']['jogo'].value(), 'Catan')
        self.assertContains(resposta, 'list="jogos-loja"')

    def test_os_nomes_das_sugestoes_estao_na_pagina(self):
        """É deles que o static/js/de_quem.js tira a lista que aparece ao tocar no campo."""
        resposta = self.client.get(reverse('mesas:criar_mesa'), {'loja': 'dalaran'})
        self.assertContains(resposta, '<datalist id="jogos-loja">')
        self.assertContains(resposta, '<datalist id="jogos-eu">')
        self.assertContains(resposta, '<option value="Catan"></option>')

    def test_jogo_da_loja(self):
        self.criar()
        mesa = Mesa.objects.get()
        self.assertEqual((mesa.jogo, mesa.leva_o_jogo), (self.catan, False))

    def test_jogo_da_loja_de_nome_comprido(self):
        nome = 'Um jogo de nome comprido: edição de colecionador para muitos amigos e os amigos deles'
        acervo.por_no_acervo(self.loja, nome)
        self.criar(jogo=nome)
        self.assertEqual(Mesa.objects.get().jogo.nome, nome)

    def test_jogo_que_a_loja_nao_tem_ou_esta_fora_da_estante(self):
        for nome in ('Tormenta20', 'Dixit', 'Nunca Vi'):
            with self.subTest(nome):
                self.assertContains(self.criar(jogo=nome), f'A loja não tem {nome} na estante.')
        self.assertFalse(Mesa.objects.exists())

    def test_eu_levo_um_jogo_do_catalogo(self):
        resposta = self.criar(de_quem='eu', jogo='tormenta20', tipo='tabuleiro')
        mesa = Mesa.objects.get()
        self.assertRedirects(resposta, mesa.get_absolute_url())
        self.assertEqual((mesa.jogo, mesa.leva_o_jogo), (self.jogo, True))
        self.assertContains(self.client.get(mesa.get_absolute_url()), 'Você leva o jogo.')
        self.client.logout()
        self.assertContains(self.client.get(mesa.get_absolute_url()), 'leva o jogo.')

    def test_eu_levo_um_jogo_novo_que_nao_vira_sugestao(self):
        self.criar(de_quem='eu', jogo='Root', tipo='tabuleiro')
        root = Mesa.objects.get().jogo
        self.assertEqual((root.nome, root.slug, root.tipo, root.sugerido), ('Root', 'root', Jogo.Tipo.TABULEIRO, True))
        form = self.client.get(reverse('mesas:criar_mesa')).context['form']
        self.assertNotIn(root, form.sugestoes['eu'])
        self.assertFalse(self.loja.acervo.filter(jogo=root).exists())
        acervo.por_no_acervo(self.loja, 'ROOT')  # a loja comprou: o mesmo jogo, agora sugerido
        root.refresh_from_db()
        self.assertFalse(root.sugerido)

    def test_mesa_recusada_nao_deixa_o_jogo_para_tras(self):
        self.criar_mesa(as_(19).replace(day=11), as_(22).replace(day=11), organizador=self.jogadores[0])
        self.assertContains(self.criar(de_quem='eu', jogo='Root'), 'Você já está')
        self.assertFalse(Jogo.objects.filter(nome='Root').exists())

    def test_nome_improprio(self):
        self.assertContains(self.criar(de_quem='eu', jogo='Merda'), 'Palavras impróprias são proibidas.')

    def avisa(self, inicio, fim, jogo=None):
        return acervo.aviso_de_copias(self.loja, jogo or self.itens['Azul'].jogo, inicio, fim)

    def test_a_unica_copia_em_uso_so_avisa(self):
        azul = self.itens['Azul'].jogo
        self.criar_mesa(as_(19).replace(day=11), as_(21).replace(day=11), jogo=azul)
        resposta = self.client.get(reverse('mesas:estimativa_da_mesa'), self.dados(jogo='Azul'), headers=HTMX)
        self.assertContains(resposta, 'A única cópia de Azul já está em outra mesa nesse horário.')
        self.assertNotContains(
            self.client.get(reverse('mesas:estimativa_da_mesa'), self.dados(jogo='Azul', de_quem='eu'), headers=HTMX), 'cópia')
        self.criar(jogo='Azul')
        self.assertEqual(Mesa.objects.filter(jogo=azul).count(), 2)

    def test_so_conta_quem_usa_a_copia_ao_mesmo_tempo(self):
        azul = self.itens['Azul'].jogo
        self.criar_mesa(as_(14), as_(16), jogo=azul)
        self.assertEqual(self.avisa(as_(16), as_(18)), '')  # uma acaba quando a outra começa
        self.assertTrue(self.avisa(as_(15), as_(18)))
        Mesa.objects.update(leva_o_jogo=True)
        self.assertEqual(self.avisa(as_(15), as_(18)), '')

    def test_duas_copias(self):
        self.criar_mesa(as_(14), as_(16), jogo=self.catan)
        self.criar_mesa(as_(16), as_(18), jogo=self.catan)  # uma depois da outra: usam uma cópia só
        self.assertEqual(self.avisa(as_(14), as_(18), self.catan), '')
        self.criar_mesa(as_(15), as_(17), jogo=self.catan)
        self.assertEqual(self.avisa(as_(14), as_(18), self.catan), 'As 2 cópias de Catan já estão em outras mesas nesse horário.')

    def test_loja_sem_acervo_continua_com_a_lista(self):
        JogoDaLoja.objects.all().delete()
        self.client.post(reverse('mesas:criar_mesa'), self.dados(jogo=self.jogo.pk))
        self.assertEqual(Mesa.objects.get().jogo, self.jogo)


class EquipeTests(AcervoTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.dono)

    def test_so_a_equipe(self):
        self.client.force_login(self.mestre)
        pk = self.itens['Azul'].pk
        for url in (self.url('acervo'), self.url('acervo_adicionar'), self.url('acervo_colar'), self.url('acervo_editar', pk=pk)):
            self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(self.url('acervo_mudar', pk=pk), {'acao': 'mais'}).status_code, 403)

    def mudar(self, acao, nome='Azul'):
        resposta = self.client.post(self.url('acervo_mudar', pk=self.itens[nome].pk), {'acao': acao}, headers=HTMX)
        self.itens[nome].refresh_from_db()
        return resposta

    def test_copias_e_estante(self):
        self.assertContains(self.client.get(self.url('acervo')), '4 jogos na estante · 5 cópias · 1 sem a ficha completa')
        resposta = self.mudar('mais')
        assert_pedaco(self, resposta, '<li id="jogo-')
        self.assertContains(resposta, 'hx-swap-oob="true">4 jogos na estante · 6 cópias')
        self.mudar('menos')
        self.mudar('menos')
        self.assertEqual(self.itens['Azul'].copias, 1)
        self.assertContains(self.mudar('tirar'), 'Fora da estante')
        self.assertFalse(self.itens['Azul'].na_estante)
        self.mudar('voltar')
        self.assertTrue(self.itens['Azul'].na_estante)

    def test_adicionar_e_editar(self):
        self.client.post(self.url('acervo_adicionar'), {'nome': 'Root', 'copias': 1, 'pessoas_de': 2, 'pessoas_ate': 4, 'minutos': 90, 'dificuldade': 'medio'})
        root = self.loja.acervo.get(jogo__nome='Root')
        self.assertEqual((root.pessoas_ate, root.para_quem, root.jogo.tipo), (4, 'Pede alguma prática', Jogo.Tipo.TABULEIRO))
        resposta = self.client.post(self.url('acervo_editar', pk=root.pk), {'copias': 1, 'pessoas_de': 5, 'pessoas_ate': 4})
        self.assertContains(resposta, 'Precisa ser igual ou maior que o mínimo.')
        self.client.post(self.url('acervo_editar', pk=root.pk), {'acao': 'apagar'})
        self.assertFalse(self.loja.acervo.filter(pk=root.pk).exists())
        self.assertTrue(Jogo.objects.filter(nome='Root').exists())

    def test_ler_a_lista(self):
        linhas = acervo.ler_lista(self.loja, '7 Wonders\n\n catan  3 \nBristol 1350\nDixit, 2\nazul\nPato x2\n')
        self.assertEqual([(l.nome, l.copias, l.item is not None) for l in linhas], [
            ('7 Wonders', None, False), ('catan', 3, True), ('Bristol 1350', None, False),
            ('Dixit', 2, True), ('azul', None, True), ('Pato', 2, False)])

    def test_colar_mostra_antes_e_so_grava_no_segundo_toque(self):
        lista = 'Catan 3\nPato 2\nAzul'
        resposta = self.client.post(self.url('acervo_colar'), {'lista': lista, 'acao': 'conferir'})
        self.assertContains(resposta, '3 jogos, 1 novo')
        self.assertEqual(self.loja.acervo.count(), 5)
        self.client.post(self.url('acervo_colar'), {'lista': lista, 'acao': 'adicionar'})
        copias = dict(self.loja.acervo.values_list('jogo__nome', 'copias'))
        self.assertEqual((copias['Catan'], copias['Pato'], copias['Azul']), (3, 2, 1))
        self.assertEqual(self.loja.acervo.get(jogo__nome='Catan').minutos, 90)  # a ficha continua

    def importar(self, conteudo):
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / 'jogos.json'
            arquivo.write_text(conteudo, encoding='utf-8')
            call_command('importar_acervo', 'dalaran', arquivo, stdout=StringIO())

    def test_importar_do_arquivo(self):
        self.importar(json.dumps([{'nome': 'Agricola', 'de': 1, 'ate': 4, 'minutos': 120, 'dificuldade': 'Médio'}, {'nome': 'CATAN', 'dificuldade': None}]))
        item = self.loja.acervo.get(jogo__nome='Agricola')
        self.assertEqual((item.pessoas_de, item.minutos, item.dificuldade, item.copias), (1, 120, 'medio', 1))
        self.assertEqual(self.loja.acervo.count(), 6)
        with self.assertRaises(CommandError):
            self.importar('isto não é json')
