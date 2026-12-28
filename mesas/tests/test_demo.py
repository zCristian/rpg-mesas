"""A demonstração se renova sozinha, na primeira visita de cada dia (mesas/demo.py).

Tudo parte de uma quarta-feira, 10/03/2027, quando a agenda foi gerada. Cada teste
abre o site em outro dia e olha o que a pessoa encontra.
"""

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from mesas import demo, services
from mesas.management.commands.seed_demo import EVENTOS, PROGRAMACAO, fechada
from mesas.models import DataDiferente, EventoLoja, Jogo, Loja, LojaMembro, Mesa

from .base import FUSO

TORMENTA = 'A torre do mago'
DND = 'Início de nova campanha'


def em(dia, hora=15, mes=3, ano=2027):
    return datetime(ano, mes, dia, hora, 0, tzinfo=FUSO)


def no_dia(momento):
    return mock.patch.object(timezone, 'now', return_value=momento)


class DemoTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        with no_dia(em(10)):
            call_command('seed_demo', stdout=StringIO())
        cls.loja = Loja.objects.get(slug='dalaran')
        cls.pessoa = get_user_model().objects.create(username='vic', first_name='Vic', last_name='Souza')

    def visitar(self, momento, url=None):
        with no_dia(momento):
            resposta = self.client.get(url or self.loja.get_absolute_url())
        self.assertEqual(resposta.status_code, 200)
        return resposta

    def mesa(self, titulo, agora):
        """A mesa de exemplo que ainda vai acontecer."""
        return self.loja.mesas.get(titulo=titulo, inicio__gt=agora)

    def criar_mesa(self, inicio, titulo='Mesa da Vic'):
        """Uma mesa que uma pessoa de verdade criou pelo site."""
        return Mesa.objects.create(loja=self.loja, jogo=Jogo.objects.get(slug='dnd-5e'), organizador=self.pessoa,
                                   titulo=titulo, inicio=inicio, fim=inicio + timedelta(hours=3), vagas=4)

    def titulos(self):
        return set(self.loja.mesas.values_list('titulo', flat=True))


class HorarioDaDemoTests(DemoTestCase):
    def test_a_loja_ja_nasce_com_o_horario(self):
        horarios = {h.dia: (h.abre.hour, h.fecha.hour) for h in self.loja.horarios.all()}
        self.assertEqual(horarios, {**dict.fromkeys(range(5), (14, 22)), 5: (10, 20), 6: (14, 20)})

    def test_a_mesa_de_exemplo_nao_volta_num_dia_que_a_equipe_fechou(self):
        quinta = date(2027, 3, 18)
        DataDiferente.objects.create(loja=self.loja, tipo='fechada', de=quinta, ate=quinta, motivo='Falta de luz')
        self.loja.horarios.filter(dia=6).update(fecha=time(21))
        self.visitar(em(12))
        self.loja.refresh_from_db()
        self.assertEqual(self.loja.demo_renovada_em, date(2027, 3, 12))  # renovou mesmo, sem a mesa da história
        self.assertFalse(self.loja.mesas.filter(inicio__date=quinta).exists())
        self.assertTrue(self.loja.mesas.filter(inicio__gt=em(12)).exists())
        self.assertEqual(self.loja.datas_diferentes.count(), 1)
        self.assertEqual(self.loja.horarios.get(dia=6).fecha, time(21))  # a mudança da equipe fica

    def test_o_inicio_do_servidor_cadastra_o_horario_que_falta_e_so_ele(self):
        self.loja.horarios.all().delete()
        antes = self.titulos()
        with no_dia(em(10)):
            call_command('seed_demo', '--se-vazio', stdout=StringIO())
        self.assertEqual((self.loja.horarios.count(), self.titulos()), (7, antes))
        self.loja.horarios.filter(dia=6).delete()  # a loja passou a não abrir no domingo
        with no_dia(em(10)):
            call_command('seed_demo', '--se-vazio', stdout=StringIO())
        self.assertEqual(self.loja.horarios.count(), 6)

    def test_a_demo_de_antes_da_area_da_loja_ganha_o_horario(self):
        self.loja.horarios.all().delete()
        self.visitar(em(12))
        self.assertEqual(self.loja.horarios.count(), 7)


class RenovacaoTests(DemoTestCase):
    def test_dez_dias_depois_a_agenda_esta_cheia(self):
        resposta = self.visitar(em(20))  # sábado: tudo o que foi gerado no dia 10 já passou
        self.assertContains(resposta, TORMENTA)
        self.assertContains(resposta, 'Quinta, 25/03')
        self.assertEqual(self.mesa(TORMENTA, em(20)).vagas_restantes, 2)
        self.loja.refresh_from_db()
        self.assertEqual(self.loja.demo_renovada_em, date(2027, 3, 20))

    def test_a_pagina_inicial_e_o_painel_tambem_renovam(self):
        LojaMembro.objects.create(loja=self.loja, usuario=self.pessoa)
        for dia, url in [(20, '/'), (21, '/l/dalaran/painel/')]:
            with self.subTest(url):
                with no_dia(em(dia)):
                    self.client.force_login(self.pessoa)
                self.visitar(em(dia), url)
                self.loja.refresh_from_db()
                self.assertEqual(self.loja.demo_renovada_em, date(2027, 3, dia))

    def test_no_mesmo_dia_so_a_primeira_visita_renova(self):
        self.visitar(em(11, hora=0))
        dnd = self.mesa(DND, em(11))
        services.entrar_na_mesa(dnd, self.pessoa, agora=em(11, hora=9))
        self.visitar(em(11, hora=23))
        self.assertTrue(dnd.inscricoes.filter(usuario=self.pessoa).exists())

    def test_no_dia_seguinte_as_mesas_de_exemplo_recomecam(self):
        """É o que o aviso da página diz: "refeitas todo dia". A história da demo volta a ter 2 vagas."""
        services.entrar_na_mesa(self.mesa(DND, em(10)), self.pessoa, agora=em(10))
        self.visitar(em(11))
        dnd = self.mesa(DND, em(11))
        self.assertEqual(dnd.vagas_restantes, 2)
        self.assertFalse(dnd.inscricoes.filter(usuario=self.pessoa).exists())

    def test_o_link_de_uma_mesa_de_exemplo_continua_abrindo(self):
        """A mesa de sexta, mandada no WhatsApp na quarta: abre na quinta e, depois do jogo, como encerrada."""
        antes = self.mesa('O sítio abandonado', em(10))
        self.visitar(em(11))
        depois = Mesa.objects.get(pk=antes.pk)
        self.assertEqual((depois.titulo, depois.inicio, depois.checkin_token), (antes.titulo, antes.inicio, antes.checkin_token))
        self.visitar(em(14))
        self.assertContains(self.visitar(em(14), antes.get_absolute_url()), 'Esta mesa já aconteceu')

    def test_a_primeira_visita_espera_pouco(self):
        """Cada consulta atravessa a rede até o banco: eram quase 2 mil, uma a uma."""
        with no_dia(em(20)), CaptureQueriesContext(connection) as consultas:
            demo.manter_em_dia()
        self.assertLess(len(consultas), 40)

    def test_em_dia_custa_uma_consulta(self):
        with no_dia(em(10, hora=22)), self.assertNumQueries(1):
            demo.manter_em_dia()


class OQueFicaTests(DemoTestCase):
    """A renovação refaz só o que é de exemplo."""

    def test_a_mesa_de_uma_pessoa_fica_ate_o_dia_dela(self):
        """A mesa preparada na véspera da apresentação não some de manhã."""
        self.criar_mesa(em(11, hora=16))
        self.visitar(em(11, hora=9))
        self.assertIn('Mesa da Vic', self.titulos())
        self.visitar(em(12, hora=9))
        self.assertNotIn('Mesa da Vic', self.titulos())

    def test_quem_entrou_na_mesa_de_uma_pessoa_continua_nela(self):
        mesa = self.criar_mesa(em(13, hora=10))
        ana = get_user_model().objects.create(username='ana.real')
        services.entrar_na_mesa(mesa, ana, agora=em(10))
        self.visitar(em(11))
        self.assertTrue(mesa.inscricoes.filter(usuario=ana).exists())

    def test_o_evento_cadastrado_no_admin_fica(self):
        EventoLoja.objects.create(loja=self.loja, titulo='Pré-lançamento', inicio=em(13, 10), fim=em(13, 12))
        self.visitar(em(11))
        self.assertCountEqual(self.loja.eventos.filter(fim__gt=em(11)).values_list('titulo', flat=True),
                              ['Pré-lançamento', *(evento.titulo for evento in EVENTOS)])
        self.visitar(em(14))
        self.assertFalse(self.loja.eventos.filter(titulo='Pré-lançamento').exists())

    def test_o_que_a_equipe_mudou_na_loja_fica(self):
        Loja.objects.filter(pk=self.loja.pk).update(lugares=30, preco_hora=Decimal('25.00'), endereco='Rua Nova, 10')
        Jogo.objects.filter(slug='dnd-5e').update(nome='D&D 5e')
        self.visitar(em(11))
        self.loja.refresh_from_db()
        self.assertEqual((self.loja.lugares, self.loja.preco_hora, self.loja.endereco), (30, Decimal('25.00'), 'Rua Nova, 10'))
        self.assertEqual(Jogo.objects.get(slug='dnd-5e').nome, 'D&D 5e')

    def test_com_a_loja_menor_ou_cheia_renova_assim_mesmo(self):
        """O torneio pede 12 lugares e a loja ficou com 8; na quinta, já tem a mesa de alguém."""
        Loja.objects.filter(pk=self.loja.pk).update(lugares=8)
        self.criar_mesa(em(18, hora=19))
        self.visitar(em(17))
        self.assertIn('Mesa da Vic', self.titulos())
        self.loja.refresh_from_db()  # com os 8 lugares
        tormenta = self.mesa(TORMENTA, em(17))
        self.assertEqual(services.estado_da_mesa(tormenta, em(17)).situacao, services.Situacao.LOJA_CHEIA)

    def test_a_loja_que_virou_de_verdade_nunca_mais_e_mexida(self):
        Loja.objects.filter(pk=self.loja.pk).update(demonstracao=False)
        antes = list(self.loja.mesas.values_list('pk', 'inicio'))
        self.visitar(em(20))
        call_command('seed_demo', '--renovar', stdout=StringIO())
        self.assertEqual(list(self.loja.mesas.values_list('pk', 'inicio')), antes)
        for comando in ([], ['--recriar']):
            with self.assertRaisesMessage(CommandError, 'não é mais uma loja de demonstração'):
                call_command('seed_demo', *comando, stdout=StringIO())
        # Nem quando ela ainda está vazia, no início do servidor.
        self.loja.mesas.all().delete()
        self.loja.eventos.all().delete()
        call_command('seed_demo', '--se-vazio', stdout=StringIO())
        self.assertFalse(self.loja.mesas.exists())


class AntesDeRenovarSozinhaTests(DemoTestCase):
    def test_a_agenda_de_uma_versao_anterior_comeca_do_zero(self):
        """A que está no ar tem eventos que não existem mais e mesas de teste: sai tudo."""
        Loja.objects.filter(pk=self.loja.pk).update(demo_renovada_em=None)
        EventoLoja.objects.create(loja=self.loja, titulo='Torneio de Catan', inicio=em(13, 14), fim=em(13, 18), lugares=12)
        self.criar_mesa(em(13, hora=10))
        self.visitar(em(10))
        self.assertEqual(self.loja.mesas.count(), len(PROGRAMACAO))
        self.assertFalse(self.loja.eventos.filter(titulo='Torneio de Catan').exists())


class SeAGeracaoFalharTests(DemoTestCase):
    def test_a_pagina_abre_com_a_agenda_que_havia(self):
        antes = self.titulos()
        with mock.patch.object(demo, 'call_command', side_effect=CommandError('Faltam jogadores')):
            with self.assertLogs('mesas.demo', 'ERROR'):
                self.visitar(em(11))
        self.assertEqual(self.titulos(), antes)


class DiaAposDiaTests(TestCase):
    def test_tres_semanas_seguidas_passando_pelas_festas(self):
        """O site no ar de 20/12 a 09/01, renovado um dia depois do outro."""
        dia = em(20, mes=12, ano=2026)
        with no_dia(dia):
            call_command('seed_demo', stdout=StringIO())
        loja = Loja.objects.get(slug='dalaran')
        for _ in range(20):
            dia += timedelta(days=1)
            with self.subTest(f'{dia:%d/%m}'):
                with no_dia(dia):
                    demo.manter_em_dia()
                loja.refresh_from_db()
                self.assertEqual(loja.demo_renovada_em, dia.date())
                mesas = list(loja.mesas.prefetch_related('inscricoes'))
                self.assertEqual(len(mesas), len(PROGRAMACAO))
                self.assertFalse([mesa for mesa in mesas if fechada(timezone.localdate(mesa.inicio))])
                self.assertLessEqual(services.pico_de_ocupacao(loja, min(mesa.inicio for mesa in mesas)).lugares, loja.lugares)
                self.assertFalse(self.em_dois_lugares(mesas))

    def em_dois_lugares(self, mesas):
        """Quem estaria em duas mesas ao mesmo tempo."""
        horarios = defaultdict(list)
        for mesa in mesas:
            for pessoa in [mesa.organizador_id, *(inscricao.usuario_id for inscricao in mesa.inscricoes.all())]:
                horarios[pessoa].append((mesa.inicio, mesa.fim))
        return [pessoa for pessoa, lista in horarios.items()
                if any(fim > inicio for (_, fim), (inicio, _) in zip(sorted(lista), sorted(lista)[1:]))]
