"""Testes do comando seed_demo: os dados da demo seguem as regras do sistema.

Conferem as regras olhando o banco, sem confiar no que o comando diz de si.
"""

from datetime import timedelta
from decimal import Decimal
from importlib import import_module
from io import StringIO

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import TestCase
from django.utils import timezone

from mesas.forms import DURACOES, HORARIOS
from mesas.management.commands.seed_demo import LOJA
from mesas.models import EventoLoja, Inscricao, Loja, Mesa
from mesas.painel import periodo_por_semanas, painel_da_loja
from mesas.services import pico_de_ocupacao


def rodar(*args):
    call_command('seed_demo', *args, stdout=StringIO())


class SeedDemoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        rodar()
        cls.loja = Loja.objects.get(slug='dalaran')
        cls.agora = timezone.now()

    def test_mesa_da_historia_tormenta_na_quinta_com_2_vagas_e_16_reais(self):
        mesa = Mesa.objects.get(loja=self.loja, jogo__slug='tormenta20', inicio__gt=self.agora)
        inicio = timezone.localtime(mesa.inicio)
        self.assertEqual((inicio.weekday(), inicio.hour), (3, 19))  # quinta, 19h
        self.assertEqual(mesa.vagas_restantes, 2)
        self.assertEqual(mesa.custo_por_pessoa(), Decimal('16.00'))

    def test_agenda_tem_mesas_nos_proximos_7_dias_e_uma_lotada_com_espera(self):
        futuras = Mesa.objects.filter(loja=self.loja, inicio__gt=self.agora)
        self.assertTrue(futuras.exists())
        self.assertLessEqual(max(m.inicio for m in futuras) - self.agora, timedelta(days=8))
        lotada = futuras.get(jogo__slug='ordem-paranormal')
        self.assertTrue(lotada.lotada)
        self.assertEqual(lotada.inscricoes.filter(status=Inscricao.Status.ESPERA).count(), 2)

    def test_historico_tem_mesas_realizadas_e_faltas(self):
        passadas = Mesa.objects.filter(loja=self.loja, fim__lt=self.agora)
        realizadas = [m for m in passadas if m.realizada(self.agora)]
        self.assertGreater(len(realizadas), 0)
        self.assertLess(len(realizadas), passadas.count())  # tem mesa vazia e cancelada
        confirmados = Inscricao.objects.filter(mesa__in=passadas, mesa__status='aberta', status='confirmado')
        presentes = confirmados.filter(checkin_em__isnull=False).count()
        self.assertTrue(0.7 < presentes / confirmados.count() < 1.0)  # presença realista, com faltas

    def test_capacidade_da_loja_nunca_e_ultrapassada(self):
        inicio = Mesa.objects.filter(loja=self.loja).order_by('inicio').first().inicio
        self.assertLessEqual(pico_de_ocupacao(self.loja, inicio).lugares, self.loja.lugares)

    def test_toda_mesa_poderia_ter_sido_criada_no_site(self):
        for mesa in Mesa.objects.filter(loja=self.loja):
            with self.subTest(mesa.titulo):
                self.assertIn(timezone.localtime(mesa.inicio).time(), HORARIOS)
                self.assertIn(mesa.duracao / timedelta(minutes=1), DURACOES)  # horas cheias: a loja cobra por hora

    def test_uma_pessoa_ocupa_um_lugar_so_por_horario(self):
        compromissos = {}  # usuário -> [(inicio, fim)], como organizador ou inscrito ativo
        for mesa in Mesa.objects.filter(loja=self.loja, status=Mesa.Status.ABERTA):
            pessoas = [mesa.organizador_id] + list(
                mesa.inscricoes.exclude(status=Inscricao.Status.CANCELADO).values_list('usuario_id', flat=True)
            )
            for pessoa in pessoas:
                for inicio, fim in compromissos.get(pessoa, []):
                    self.assertFalse(mesa.inicio < fim and inicio < mesa.fim,
                                     f'usuário {pessoa} em duas mesas ao mesmo tempo')
                compromissos.setdefault(pessoa, []).append((mesa.inicio, mesa.fim))

    def test_check_in_so_de_confirmados_e_dentro_da_janela(self):
        for inscricao in Inscricao.objects.filter(checkin_em__isnull=False).select_related('mesa'):
            self.assertEqual(inscricao.status, Inscricao.Status.CONFIRMADO)
            self.assertTrue(inscricao.mesa.checkin_aberto(inscricao.checkin_em))

    def test_ninguem_entra_com_usuario_de_demo(self):
        User = get_user_model()
        self.assertFalse(any(u.has_usable_password() for u in User.objects.all()))

    def test_tem_evento_que_ocupa_lugares_e_evento_informativo(self):
        lugares = sorted(EventoLoja.objects.filter(loja=self.loja).values_list('lugares', flat=True))
        self.assertEqual(lugares[0], 0)
        self.assertGreater(lugares[-1], 0)


class HistoriaDoPainelTests(TestCase):
    """Os insights do painel (M5) contam a história de cada organizador nas últimas 4 semanas.

    As datas dependem do dia em que a demo roda: os testes conferem só o que vale
    em qualquer dia da semana.
    """

    @classmethod
    def setUpTestData(cls):
        rodar()
        cls.loja = Loja.objects.get(slug='dalaran')
        cls.painel = painel_da_loja(cls.loja, periodo_por_semanas('4'))

    def organizador(self, username):
        return next(o for o in self.painel.organizadores if o.pessoa.username == username)

    def jogo(self, slug):
        return next(item for item in self.painel.jogos if item.jogo.slug == slug)

    def test_oito_semanas_de_historico_que_crescem(self):
        mais_antiga = Mesa.objects.filter(loja=self.loja).order_by('inicio').first()
        self.assertGreater(timezone.now() - mais_antiga.inicio, timedelta(weeks=7))
        self.assertTrue(all(semana.horas for semana in self.painel.evolucao))
        self.assertGreater(self.painel.ultimos.horas, self.painel.anteriores.horas)

    def test_bruno_traz_gente_nova_e_diego_joga_com_o_mesmo_grupo(self):
        mais_novas = max(self.painel.organizadores, key=lambda o: o.novas)
        self.assertEqual(mais_novas.pessoa.username, 'bruno.almeida')
        self.assertGreaterEqual(mais_novas.novas, 6)
        self.assertEqual(self.organizador('diego.martins').novas, 0)
        self.assertIn('pessoas novas nas mesas de Bruno A.', [d.frase for d in self.painel.destaques][1])

    def test_catan_tem_fila_dois_exemplares_em_uso_e_publico_fiel(self):
        catan = self.jogo('catan')
        self.assertEqual(max(self.painel.jogos, key=lambda item: item.de_fora), catan)
        self.assertGreaterEqual(catan.de_fora, 3)
        self.assertIn('ficaram de fora das mesas de Catan', self.painel.destaques[0].frase)
        self.assertEqual(catan.ao_mesmo_tempo, 2)
        self.assertGreaterEqual(catan.repetiram, 3)

    def test_os_4_destaques_aparecem_e_o_ultimo_e_o_publico_fiel(self):
        self.assertEqual(len(self.painel.destaques), 4)
        self.assertIn('3 vezes ou mais. Público para', self.painel.destaques[3].frase)
        self.assertEqual(self.painel.destaques[2].frase, '19h de quinta e sexta: os horários mais cheios.')

    def test_camila_lota_com_lista_de_espera(self):
        ordem = self.jogo('ordem-paranormal')
        self.assertEqual(ordem.com_fila, ordem.mesas)

    def test_proxima_quinta_tem_duas_mesas_de_catan_ao_mesmo_tempo(self):
        # Olhando na véspera: se a demo roda numa quinta, a "próxima quinta" é daqui a 7 dias.
        primeira = Mesa.objects.filter(loja=self.loja, jogo__slug='catan', inicio__gt=timezone.now()).earliest('inicio')
        aviso, = painel_da_loja(self.loja, agora=primeira.inicio - timedelta(days=1)).ao_mesmo_tempo
        self.assertEqual((aviso.jogo.slug, aviso.mesas, timezone.localtime(aviso.quando).weekday()), ('catan', 2, 3))

    def test_tem_quem_volta_e_clientes_frequentes(self):
        frequencia = self.painel.frequencia
        self.assertGreater(frequencia.voltaram, frequencia.pessoas / 2)
        self.assertEqual(len(frequencia.frequentes), 5)
        self.assertLessEqual(frequencia.frequentes[0].dias, 12)  # realista: até 3 dias por semana


class SeedDemoDeNovoTests(TestCase):
    def test_rodar_de_novo_sem_recriar_e_recusado(self):
        rodar()
        with self.assertRaisesMessage(CommandError, '--recriar'):
            rodar()

    def test_recriar_gera_a_mesma_quantidade_sem_duplicar(self):
        rodar()
        antes = (Mesa.objects.count(), Inscricao.objects.count(), get_user_model().objects.count())
        rodar('--recriar')
        depois = (Mesa.objects.count(), Inscricao.objects.count(), get_user_model().objects.count())
        self.assertEqual(antes, depois)

    def test_recriar_nao_mexe_em_outras_lojas(self):
        outra = Loja.objects.create(nome='Yona', slug='yona', endereco='Rua', cidade='Joinville',
                                    lugares=10, modelo_cobranca=Loja.ModeloCobranca.CONSUMO)
        rodar()
        EventoLoja.objects.create(loja=outra, titulo='Noite casual', lugares=0,
                                  inicio=timezone.now(), fim=timezone.now() + timedelta(hours=2))
        rodar('--recriar')
        self.assertTrue(EventoLoja.objects.filter(loja=outra).exists())

    def test_se_vazio_cria_tudo_no_primeiro_deploy(self):
        rodar('--se-vazio')
        self.assertTrue(Mesa.objects.filter(loja__slug='dalaran').exists())

    def test_se_vazio_nao_mexe_em_nada_se_ja_tem_dados(self):
        # A cada reinício do servidor: nem a agenda nem a loja (mudada no admin) mudam.
        rodar()
        Loja.objects.filter(slug='dalaran').update(lugares=30)
        mesas_antes = list(Mesa.objects.order_by('pk').values_list('pk', 'inicio'))
        rodar('--se-vazio')
        self.assertEqual(list(Mesa.objects.order_by('pk').values_list('pk', 'inicio')), mesas_antes)
        self.assertEqual(Loja.objects.get(slug='dalaran').lugares, 30)

    def test_se_vazio_e_recriar_juntos_sao_recusados(self):
        with self.assertRaises(CommandError):
            rodar('--se-vazio', '--recriar')


class EnderecoDaDemoTests(TestCase):
    """A migration 0004 troca só o texto provisório da loja de demonstração."""

    def depois_da_migration(self, **loja):
        dados = {'nome': 'Loja', 'slug': 'dalaran', 'endereco': 'Endereço de demonstração', 'cidade': 'Joinville',
                 'lugares': 10, 'modelo_cobranca': Loja.ModeloCobranca.CONSUMO, 'demonstracao': True, **loja}
        loja = Loja.objects.create(**dados)
        import_module('mesas.migrations.0004_endereco_da_demo').endereco_da_dalaran(apps, None)
        loja.refresh_from_db()
        return loja.endereco

    def test_troca_o_texto_provisorio(self):
        self.assertEqual(self.depois_da_migration(), LOJA['endereco'])

    def test_nao_mexe_no_que_a_equipe_escreveu_nem_em_outra_loja(self):
        self.assertEqual(self.depois_da_migration(endereco='Rua Nova, 10'), 'Rua Nova, 10')
        self.assertEqual(self.depois_da_migration(slug='yona'), 'Endereço de demonstração')
