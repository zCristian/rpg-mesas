"""A peça de cada pessoa com a cor que ela escolheu, e a chave que liga e desliga tudo."""

import re
from datetime import timedelta
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from mesas.models import Inscricao, LojaMembro
from mesas.tests.base import LojaTestCase

from . import etapas
from .aparencia import MOLDURA_SIMPLES, PADRAO, montar, vestir
from .catalogo import CORES, TITULOS
from .models import Escolha


class CatalogoTests(SimpleTestCase):
    def test_toda_cor_tem_a_face_e_a_lateral_no_css(self):
        css = Path(settings.BASE_DIR, 'static/css/componentes/aparencia.css').read_text()
        tokens = Path(settings.BASE_DIR, 'static/css/base/tokens.css').read_text()
        for slug in CORES:
            with self.subTest(cor=slug):
                regra = re.search(rf'\.peca-cor-{slug} {{(.*?)}}', css, re.S)
                self.assertIsNotNone(regra)
                usados = re.findall(r'--assento-(?:face|lado|fundo): var\((--[\w-]+)\)', regra[1])
                self.assertEqual(len(usados), 3)
                for token in usados:
                    self.assertIn(f'  {token}: #', tokens)


@override_settings(COSMETICOS=True)
class VestirTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.ana, cls.bia, cls.caio = [User.objects.create(username=nome) for nome in ('ana', 'bia', 'caio')]
        Escolha.objects.create(usuario=cls.ana, cor='vinho')

    def test_cada_pessoa_com_a_sua_cor_e_tres_consultas(self):
        with self.assertNumQueries(3):  # as escolhas, as mesas jogadas e as organizadas
            vestir([self.ana, self.bia, self.caio])
        self.assertEqual([p.aparencia.cor for p in (self.ana, self.bia, self.caio)], ['vinho', '', ''])

    def test_uma_cor_que_saiu_do_catalogo_volta_ao_padrao(self):
        Escolha.objects.filter(usuario=self.ana).update(cor='festa-junina')
        vestir([self.ana])
        self.assertEqual(self.ana.aparencia, PADRAO)

    def test_so_aceita_cor_do_catalogo(self):
        with self.assertRaises(ValidationError):
            Escolha(usuario=self.bia, cor='branco').full_clean()
        Escolha(usuario=self.bia, cor='cobre').full_clean()

    def test_sem_ninguem_nao_consulta(self):
        with self.assertNumQueries(0):
            vestir([])

    @override_settings(COSMETICOS=False)
    def test_desligado_nao_le_o_banco(self):
        with self.assertNumQueries(0):
            vestir([self.ana])
        self.assertFalse(hasattr(self.ana, 'aparencia'))


class NasPaginasTests(LojaTestCase):
    """Quem organiza é vinho; o primeiro jogador, cobre; o segundo não escolheu."""

    def setUp(self):
        agora = timezone.now()
        self.mesa = self.criar_mesa(agora + timedelta(minutes=30), agora + timedelta(hours=3), confirmados=2, vagas=4)
        Escolha.objects.create(usuario=self.mestre, cor='vinho')
        Escolha.objects.create(usuario=self.jogadores[0], cor='cobre')
        LojaMembro.objects.create(loja=self.loja, usuario=self.mestre)

    def abrir(self, caminho='', pessoa=None):
        self.client.logout()
        if pessoa:
            self.client.force_login(pessoa)
        resposta = self.client.get(self.mesa.get_absolute_url() + caminho)
        self.assertEqual(resposta.status_code, 200)
        return resposta

    @override_settings(COSMETICOS=True)
    def test_na_mesa_quem_organiza_e_quem_joga(self):
        resposta = self.abrir()
        self.assertContains(resposta, 'peca-cor-vinho', count=1)
        self.assertContains(resposta, 'peca-cor-cobre', count=1)
        self.assertContains(resposta, 'peca-cor-', count=2)

    @override_settings(COSMETICOS=True)
    def test_em_quem_ja_chegou_na_mesa_na_tela_do_codigo_e_na_atualizacao(self):
        Inscricao.objects.filter(usuario=self.jogadores[0]).update(checkin_em=timezone.now())
        for caminho in ('', 'qr/', 'qr/presenca/'):
            with self.subTest(caminho=caminho):
                self.assertContains(self.abrir(caminho, self.mestre), 'peca-cor-cobre', count=1)

    @override_settings(COSMETICOS=False)
    def test_desligado_ninguem_tem_cor(self):
        for caminho in ('', 'qr/'):
            with self.subTest(caminho=caminho):
                self.assertNotContains(self.abrir(caminho, self.mestre), 'peca-cor-')

    @override_settings(COSMETICOS=True)
    def test_ligar_custa_uma_consulta_por_lista_seja_qual_for_o_numero_de_pessoas(self):
        def consultas():
            with CaptureQueriesContext(connection) as lidas:
                self.abrir()
            return sum('cosmeticos_escolha' in c['sql'] for c in lidas)

        self.assertEqual(consultas(), 1)
        for pessoa in self.jogadores[2:4]:
            Inscricao.objects.create(mesa=self.mesa, usuario=pessoa, status=Inscricao.Status.CONFIRMADO)
        self.assertEqual(consultas(), 1)


class EtapasTests(SimpleTestCase):
    """Linha na 1ª mesa, moldura na 4ª, adereço na 10ª."""

    def test_a_mesa_em_que_cada_etapa_chega(self):
        for mesas, etapa in [(0, etapas.SEM_BORDA), (1, etapas.LINHA), (3, etapas.LINHA), (4, etapas.MOLDURA),
                             (9, etapas.MOLDURA), (10, etapas.ADERECO), (40, etapas.ADERECO)]:
            with self.subTest(mesas=mesas):
                self.assertEqual(etapas.etapa_com(mesas), etapa)

    def test_o_que_falta(self):
        self.assertEqual(etapas.o_que_falta(0), 'A primeira borda chega com a primeira mesa.')
        self.assertEqual(etapas.o_que_falta(1), 'Faltam 3 mesas para a moldura.')
        self.assertEqual(etapas.o_que_falta(3), 'Falta 1 mesa para a moldura.')
        self.assertEqual(etapas.o_que_falta(4), 'Faltam 6 mesas para o adereço.')
        self.assertEqual(etapas.o_que_falta(10), '')

    def test_o_titulo_veste_o_conjunto_aos_poucos(self):
        kraken = TITULOS['kraken']
        nada, linha, moldura, tudo = [montar(titulo='kraken', mesas=n) for n in (0, 1, 4, 10)]
        self.assertEqual((nada.linha, nada.moldura, nada.adereco), ('', None, None))
        self.assertEqual((linha.linha, linha.moldura, linha.adereco), (kraken.linha, None, None))
        self.assertEqual((moldura.linha, moldura.moldura, moldura.adereco), ('', kraken.moldura, None))
        self.assertEqual((tudo.moldura, tudo.adereco), (kraken.moldura, kraken.adereco))

    def test_sem_titulo_e_a_linha_branca_e_depois_a_moldura_simples(self):
        self.assertTrue(montar(mesas=1).linha.startswith('#ffffff'))
        self.assertIs(montar(mesas=10).moldura, MOLDURA_SIMPLES)
        self.assertIsNone(montar(mesas=10).adereco)

    def test_trocar_uma_parte(self):
        a = montar(titulo='kraken', moldura='linha', adereco='pirata', mesas=10)
        self.assertEqual((a.linha, a.moldura, a.adereco), (TITULOS['kraken'].linha, None, TITULOS['pirata'].adereco))
        self.assertIsNone(montar(titulo='kraken', adereco='nenhum', mesas=10).adereco)
        # A escolha guardada não passa na frente da etapa.
        self.assertIsNone(montar(titulo='kraken', moldura='pirata', mesas=3).moldura)

    def test_o_que_saiu_do_catalogo_volta_ao_do_titulo(self):
        self.assertEqual(montar(titulo='saiu', moldura='saiu', adereco='saiu', mesas=10), montar(mesas=10))

    def test_todo_titulo_tem_o_desenho(self):
        for titulo in TITULOS.values():
            with self.subTest(titulo=titulo.slug):
                self.assertIn('<path', titulo.moldura.textura)
                self.assertIn('<path', titulo.adereco.atras + titulo.adereco.frente)


@override_settings(COSMETICOS=True)
class ContarMesasTests(LojaTestCase):
    """Vale a mesa que acabou, jogada com check-in ou organizada (com alguém presente)."""

    def mesa(self, dias=1, checkin=True, **extra):
        inicio = timezone.now() - timedelta(days=dias)
        mesa = self.criar_mesa(inicio, inicio + timedelta(hours=3), confirmados=2, **extra)
        if checkin:
            mesa.inscricoes.filter(usuario=self.jogadores[0]).update(checkin_em=inicio)
        return mesa

    def contar(self):
        return [etapas.mesas_de([p.pk])[p.pk] for p in (self.mestre, *self.jogadores[:2])]

    def test_conta_quem_jogou_e_quem_organizou(self):
        self.mesa(dias=2)
        self.mesa(dias=9)
        self.assertEqual(self.contar(), [2, 2, 0])  # o segundo jogador faltou

    def test_quem_organiza_uma_e_joga_outra_soma(self):
        self.mesa(dias=2)
        self.mesa(dias=9, organizador=self.jogadores[11])
        outra = self.mesa(dias=16, organizador=self.jogadores[0], checkin=False)
        outra.inscricoes.filter(usuario=self.jogadores[0]).delete()
        outra.inscricoes.update(checkin_em=outra.inicio)
        self.assertEqual(self.contar(), [1, 3, 1])

    def test_o_que_nao_conta(self):
        self.mesa(checkin=False)  # ninguém apareceu
        self.mesa(dias=0.01)  # ainda não acabou
        self.mesa(dias=5, status='cancelada')
        self.assertEqual(self.contar(), [0, 0, 0])


class TelaTestCase(LojaTestCase):
    def setUp(self):
        self.ana = self.jogadores[0]
        self.client.force_login(self.ana)

    def jogar(self, quantas):
        for n in range(quantas):
            inicio = timezone.now() - timedelta(days=n + 1)
            mesa = self.criar_mesa(inicio, inicio + timedelta(hours=3), confirmados=1)
            mesa.inscricoes.update(checkin_em=inicio)

    def salvar(self, **dados):
        return self.client.post('/perfil/peca/', dados, follow=True)


@override_settings(COSMETICOS=True)
class SuaPecaTests(TelaTestCase):
    def test_salvar_a_cor_e_o_titulo(self):
        resposta = self.salvar(cor='musgo', titulo='pirata')
        self.assertContains(resposta, 'Peça atualizada.')
        self.assertContains(resposta, '>Pirata</span>')
        self.assertRegex(resposta.content.decode(), r'<span class="avatar-peca">\s*<span class="assento-peca peca-cor-musgo"')
        escolha = Escolha.objects.get()
        self.assertEqual((escolha.cor, escolha.titulo), ('musgo', 'pirata'))
        self.salvar(cor='roxo', titulo='')
        escolha.refresh_from_db()
        self.assertEqual((escolha.cor, escolha.titulo), ('roxo', ''))

    def test_salvar_sem_mexer_nao_conta_como_escolher(self):
        self.assertRegex(self.client.get('/perfil/peca/').content.decode(), r'<input[^>]*value="roxo"[^>]*checked')
        self.salvar(cor='roxo', titulo='')
        self.assertFalse(Escolha.objects.exists())

    def test_o_que_nao_existe_nao_salva_nada(self):
        for dados in ({'cor': 'branco'}, {'cor': 'cobre', 'titulo': 'Rei do Mundo'}):
            with self.subTest(dados=dados):
                self.assertNotContains(self.salvar(**dados), 'Peça atualizada.')
        self.assertFalse(Escolha.objects.exists())

    def test_moldura_e_adereco_so_aparecem_quando_chegam(self):
        for jogar, moldura, adereco in ((3, False, False), (1, True, False), (6, True, True)):
            self.jogar(jogar)
            resposta = self.client.get('/perfil/peca/')
            with self.subTest(mesas=etapas.mesas_de([self.ana.pk])[self.ana.pk]):
                self.assertEqual(b'name="moldura"' in resposta.content, moldura)
                self.assertEqual(b'name="adereco"' in resposta.content, adereco)

    def test_antes_da_etapa_a_moldura_enviada_e_ignorada(self):
        self.salvar(cor='cobre', titulo='pirata', moldura='kraken')
        self.assertEqual(Escolha.objects.get().moldura, '')

    def test_a_previa_mostra_o_marcado_e_nao_salva(self):
        resposta = self.client.get('/perfil/peca/previa/?cor=vinho&titulo=druida')
        self.assertContains(resposta, 'peca-cor-vinho')
        self.assertContains(resposta, '>Druida</span>')
        self.assertNotContains(resposta, '<html')
        self.assertFalse(Escolha.objects.exists())

    def test_o_titulo_nao_aparece_na_mesa(self):
        self.salvar(cor='cobre', titulo='pirata')
        agora = timezone.now()
        mesa = self.criar_mesa(agora + timedelta(days=1), agora + timedelta(days=1, hours=3), confirmados=1)
        self.assertNotContains(self.client.get(mesa.get_absolute_url()), 'Pirata')

    def test_o_topo_custa_uma_consulta_e_o_perfil_nao_repete(self):
        for pagina in ('/', '/perfil/'):
            with self.subTest(pagina=pagina), CaptureQueriesContext(connection) as lidas:
                self.client.get(pagina)
            self.assertEqual(sum('cosmeticos_escolha' in c['sql'] for c in lidas), 1)

    def test_a_politica_de_privacidade_fala_da_peca_so_com_ela_ligada(self):
        self.assertContains(self.client.get('/privacidade/'), 'Da sua peça:')
        with override_settings(COSMETICOS=False):
            self.assertNotContains(self.client.get('/privacidade/'), 'peça')

    @override_settings(COSMETICOS=False)
    def test_desligado_a_tela_nao_existe_e_nada_muda(self):
        self.jogar(1)
        for caminho in ('', 'previa/', 'borda/'):
            self.assertEqual(self.client.post(f'/perfil/peca/{caminho}').status_code, 404)
        for pagina in ('/', '/perfil/', '/minhas-mesas/'):
            with self.subTest(pagina=pagina), CaptureQueriesContext(connection) as lidas:
                resposta = self.client.get(pagina)
            self.assertFalse(any('cosmeticos_' in c['sql'] for c in lidas))
            for coisa in ('perfil/peca', 'face-da-peca', 'data-borda'):
                self.assertNotContains(resposta, coisa)


@override_settings(COSMETICOS=True)
class BordaEvoluiuTests(TelaTestCase):
    def aviso(self, pagina='/'):
        achado = re.search(r'id="borda-titulo">(.*?)</h2>.*?id="borda-texto">(.*?)</p>',
                           self.client.get(pagina).content.decode(), re.S)
        return achado and achado.groups()

    def test_avisa_uma_vez_em_cada_etapa(self):
        self.assertIsNone(self.aviso())
        self.jogar(1)
        for pagina in ('/', '/perfil/', '/minhas-mesas/'):
            self.assertEqual(self.aviso(pagina), ('Sua primeira borda', 'Ela evolui na 4ª mesa.'))
        self.assertRedirects(self.client.post('/perfil/peca/borda/', {'etapa': 1, 'aba': 'titulo'}), '/perfil/peca/?aba=titulo')
        self.assertIsNone(self.aviso())
        self.jogar(3)
        self.assertEqual(self.aviso(), ('Sua borda evoluiu', '4 mesas jogadas. Agora dá para escolher a moldura.'))

    def test_quem_ja_tem_dez_mesas_ve_so_o_ultimo(self):
        self.jogar(10)
        self.assertEqual(self.aviso()[1], '10 mesas jogadas. Agora dá para escolher o adereço.')
        self.client.post('/perfil/peca/borda/', {'etapa': 3})
        self.assertIsNone(self.aviso())

    def test_ver_o_aviso_nao_muda_a_peca(self):
        self.salvar(cor='cobre', titulo='pirata')
        self.jogar(1)
        self.client.post('/perfil/peca/borda/', {'etapa': 1, 'aba': 'https://example.com'})
        escolha = Escolha.objects.get()
        self.assertEqual((escolha.cor, escolha.titulo, escolha.etapa_avisada), ('cobre', 'pirata', 1))


class VestirDemoTests(TestCase):
    def rodar(self):
        call_command('vestir_demo', stdout=StringIO())

    @override_settings(COSMETICOS=False)
    def test_desligado_recusa(self):
        with self.assertRaises(CommandError):
            self.rodar()

    @override_settings(COSMETICOS=True)
    def test_nao_muda_quem_ja_escolheu_e_pode_rodar_de_novo(self):
        call_command('seed_demo', stdout=StringIO())
        bruno = get_user_model().objects.get(first_name='Bruno', last_name='Almeida')
        Escolha.objects.create(usuario=bruno, cor='musgo')
        self.rodar()
        antes = dict(Escolha.objects.values_list('usuario', 'cor'))
        self.assertEqual(antes[bruno.pk], 'musgo')
        self.assertGreater(len(set(antes.values())), 4)
        self.rodar()
        self.assertEqual(dict(Escolha.objects.values_list('usuario', 'cor')), antes)
