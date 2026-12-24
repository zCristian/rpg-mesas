"""A peça de cada pessoa com a cor que ela escolheu, e a chave que liga e desliga tudo."""

import re
from datetime import timedelta
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from mesas.models import Inscricao, LojaMembro
from mesas.tests.base import LojaTestCase

from .aparencia import PADRAO, vestir
from .catalogo import CORES
from .models import Escolha


class CatalogoTests(SimpleTestCase):
    def test_toda_cor_tem_a_face_e_a_lateral_no_css(self):
        css = Path(settings.BASE_DIR, 'static/css/componentes/aparencia.css').read_text()
        tokens = Path(settings.BASE_DIR, 'static/css/base/tokens.css').read_text()
        for slug in CORES:
            with self.subTest(cor=slug):
                regra = re.search(rf'\.peca-cor-{slug} {{(.*?)}}', css, re.S)
                self.assertIsNotNone(regra)
                usados = re.findall(r'--assento-(?:face|lado): var\((--[\w-]+)\)', regra[1])
                self.assertEqual(len(usados), 2)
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

    def test_desligado_ninguem_tem_cor(self):
        for caminho in ('', 'qr/'):
            with self.subTest(caminho=caminho):
                self.assertNotContains(self.abrir(caminho, self.mestre), 'peca-cor-')

    @override_settings(COSMETICOS=True)
    def test_ligar_custa_uma_consulta_por_lista_seja_qual_for_o_numero_de_pessoas(self):
        def consultas():
            from django.db import connection
            from django.test.utils import CaptureQueriesContext
            with CaptureQueriesContext(connection) as lidas:
                self.abrir()
            return sum('cosmeticos_escolha' in c['sql'] for c in lidas)

        self.assertEqual(consultas(), 1)
        for pessoa in self.jogadores[2:4]:
            Inscricao.objects.create(mesa=self.mesa, usuario=pessoa, status=Inscricao.Status.CONFIRMADO)
        self.assertEqual(consultas(), 1)


class VestirDemoTests(TestCase):
    def rodar(self):
        call_command('vestir_demo', stdout=StringIO())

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
