"""A peça de cada pessoa com a cor que ela escolheu, e a chave que liga e desliga tudo."""

import re
from datetime import timedelta
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from mesas.models import Inscricao, LojaMembro
from mesas.tests.base import LojaTestCase

from .aparencia import PADRAO, montar, vestir
from .catalogo import CORES, MOLDURAS, PADROES, TEMAS
from .models import Escolha


class CatalogoTests(SimpleTestCase):
    def test_toda_cor_tem_a_face_e_a_lateral_no_css(self):
        css = Path(settings.BASE_DIR, 'static/css/componentes/aparencia.css').read_text()
        tokens = Path(settings.BASE_DIR, 'static/css/base/tokens.css').read_text()
        for slug in CORES:
            with self.subTest(cor=slug):
                regra = re.search(rf'\.peca-cor-{slug} {{(.*?)}}', css, re.S)
                self.assertIsNotNone(regra)
                usados = re.findall(r'--assento-(?:face|lado|fundo|trama|risca): var\((--[\w-]+)\)', regra[1])
                self.assertEqual(len(usados), 5)
                for token in usados:
                    self.assertIn(f'  {token}: #', tokens)


@override_settings(COSMETICOS=True)
class VestirTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.ana, cls.bia, cls.caio = [User.objects.create(username=nome) for nome in ('ana', 'bia', 'caio')]
        Escolha.objects.create(usuario=cls.ana, cor='vinho')

    def test_cada_pessoa_com_a_sua_cor_numa_consulta_so(self):
        with self.assertNumQueries(1):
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


class BordaTests(SimpleTestCase):
    def test_nenhuma_linha_simples_ou_uma_do_catalogo(self):
        def borda(slug):
            a = montar(moldura=slug)
            return a.linha, a.simples, a.moldura
        self.assertEqual(borda(''), (False, False, None))
        self.assertEqual(borda('linha'), (True, False, None))
        self.assertEqual(borda('simples'), (False, True, None))
        self.assertEqual(borda('corda'), (False, False, MOLDURAS['corda']))

    def test_a_que_saiu_do_catalogo_volta_a_nenhuma(self):
        self.assertEqual(montar(moldura='pirata'), PADRAO)

    def test_toda_borda_tem_o_desenho(self):
        for moldura in MOLDURAS.values():
            with self.subTest(borda=moldura.slug):
                self.assertRegex(moldura.anel + moldura.lado, r'^(#[0-9a-f]{6}){2}$')
                self.assertIn('<path', moldura.textura)


class PadraoTests(SimpleTestCase):
    def test_o_simples_vai_com_a_cor_e_o_tematico_no_lugar_dela(self):
        simples = montar(cor='vinho', padrao='escamas')
        self.assertEqual((simples.cor, simples.padrao, simples.tema), ('vinho', PADROES['escamas'], None))
        tematico = montar(cor='vinho', padrao='dragao', moldura='corda')
        self.assertEqual((tematico.cor, tematico.padrao, tematico.tema), ('', None, TEMAS['dragao']))
        self.assertEqual(tematico.moldura, MOLDURAS['corda'])

    def test_a_linha_nao_risca_o_tematico(self):
        self.assertTrue(montar(padrao='escamas', moldura='linha').linha)
        self.assertFalse(montar(padrao='dragao', moldura='linha').linha)

    def test_o_que_saiu_do_catalogo_volta_ao_liso(self):
        self.assertEqual(montar(padrao='gosma'), PADRAO)

    def test_todo_padrao_tem_o_desenho(self):
        self.assertFalse(PADROES.keys() & TEMAS.keys())
        for padrao in PADROES.values():
            with self.subTest(padrao=padrao.slug):
                self.assertIn('<path class="peca-', padrao.desenho)
        for tema in TEMAS.values():
            with self.subTest(tema=tema.slug):
                self.assertIsNotNone(finders.find(tema.arquivo))
                self.assertRegex(tema.estilo, r'^--tema-lado: #[0-9a-f]{6}; --tema-fundo: #[0-9a-f]{6}$')


@override_settings(COSMETICOS=True)
class SuaPecaTests(LojaTestCase):
    def setUp(self):
        self.ana = self.jogadores[0]
        self.client.force_login(self.ana)

    def salvar(self, **dados):
        return self.client.post('/perfil/peca/', dados, follow=True)

    def test_salvar_a_cor_e_a_borda_livres_desde_o_primeiro_dia(self):
        resposta = self.salvar(cor='musgo', moldura='corda')
        self.assertContains(resposta, 'Peça atualizada.')
        html = resposta.content.decode()
        # No topo, só a cor; no perfil, com a borda.
        self.assertRegex(html, r'<span class="avatar-peca">\s*<span class="assento-peca peca-cor-musgo" ')
        self.assertRegex(html, r'avatar-peca-grande">\s*<span class="assento-peca peca-cor-musgo peca-com-moldura"')
        escolha = Escolha.objects.get()
        self.assertEqual((escolha.cor, escolha.moldura), ('musgo', 'corda'))
        self.salvar(cor='roxo', moldura='')
        escolha.refresh_from_db()
        self.assertEqual((escolha.cor, escolha.moldura), ('roxo', ''))

    def test_salvar_sem_mexer_nao_conta_como_escolher(self):
        self.assertRegex(self.client.get('/perfil/peca/').content.decode(), r'<input[^>]*value="roxo"[^>]*checked')
        self.salvar(cor='roxo', moldura='')
        self.assertFalse(Escolha.objects.exists())

    def test_o_que_nao_existe_nao_salva_nada(self):
        for dados in ({'cor': 'branco'}, {'cor': 'cobre', 'moldura': 'ouro'}, {'padrao': 'gosma'}):
            with self.subTest(dados=dados):
                self.assertNotContains(self.salvar(**dados), 'Peça atualizada.')
        self.assertFalse(Escolha.objects.exists())

    def test_salvar_um_tematico_guarda_a_cor_para_depois(self):
        self.salvar(cor='musgo', padrao='escamas')
        resposta = self.salvar(padrao='dragao', moldura='linha')
        self.assertContains(resposta, 'img/temas/dragao', count=2)  # no topo e no perfil
        self.assertNotContains(resposta, 'peca-linha')
        escolha = Escolha.objects.get()
        self.assertEqual((escolha.cor, escolha.padrao, escolha.moldura), ('musgo', 'dragao', ''))
        # A tela abre nos temáticos, sem cor marcada.
        html = self.client.get('/perfil/peca/').content.decode()
        self.assertRegex(html, r'data-aberta>Temáticos')
        self.assertRegex(html, r'<input[^>]*value="dragao"[^>]*checked')
        self.assertNotRegex(html, r'<input[^>]*name="cor"[^>]*checked')

    def test_a_previa_mostra_o_marcado_e_nao_salva(self):
        resposta = self.client.get('/perfil/peca/previa/?cor=vinho&moldura=pedra')
        self.assertContains(resposta, 'peca-cor-vinho peca-com-moldura')
        self.assertNotContains(resposta, '<html')
        self.assertContains(self.client.get('/perfil/peca/previa/?padrao=gato'), 'img/temas/gato')
        self.assertFalse(Escolha.objects.exists())

    def test_a_borda_aparece_na_mesa(self):
        self.salvar(cor='cobre', moldura='corda')
        agora = timezone.now()
        mesa = self.criar_mesa(agora + timedelta(days=1), agora + timedelta(days=1, hours=3), confirmados=1)
        self.assertContains(self.client.get(mesa.get_absolute_url()), 'peca-cor-cobre peca-com-moldura', count=1)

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
        for caminho in ('', 'previa/'):
            self.assertEqual(self.client.get(f'/perfil/peca/{caminho}').status_code, 404)
        for pagina in ('/', '/perfil/', '/minhas-mesas/'):
            with self.subTest(pagina=pagina), CaptureQueriesContext(connection) as lidas:
                resposta = self.client.get(pagina)
            self.assertFalse(any('cosmeticos_' in c['sql'] for c in lidas))
            for coisa in ('perfil/peca', 'face-da-peca', 'img/temas'):
                self.assertNotContains(resposta, coisa)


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
