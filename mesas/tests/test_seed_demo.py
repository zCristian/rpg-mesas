"""Testes do comando seed_demo: os dados da demo seguem as regras do sistema.

Conferem as regras olhando o banco, sem confiar no que o comando diz de si. As
datas da demo são relativas ao dia em que ela roda, então os testes escolhem o
dia: uma quarta-feira comum e, à parte, as festas de fim de ano.
"""

from datetime import date, datetime, timedelta
from decimal import Decimal
from importlib import import_module
from io import StringIO
from unittest import mock

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.test import TestCase
from django.utils import timezone

from contas.celular import normalizar
from mesas.forms import DURACOES, HORARIOS
from mesas.management.commands.seed_demo import (
    ABERTA, CELULAR_DE_EXEMPLO, LOJA, PROGRAMACAO, Sessao, datas_da_sessao, fechada,
)
from mesas.models import EventoLoja, Inscricao, Jogo, Loja, Mesa
from mesas.painel import periodo_por_semanas, painel_da_loja
from mesas.services import agenda_da_loja, pico_de_ocupacao

from .base import FUSO

QUARTA_COMUM = datetime(2027, 3, 10, 15, 0, tzinfo=FUSO)  # as 8 semanas de histórico não pegam as festas


def rodar(*args, em=None):
    """Roda o comando; com `em`, como se fosse esse momento."""
    if em is None:
        return call_command('seed_demo', *args, stdout=StringIO())
    with mock.patch.object(timezone, 'now', return_value=em):
        return call_command('seed_demo', *args, stdout=StringIO())


def dia_do_inicio(coisa):
    return timezone.localdate(coisa.inicio)


class SeedDemoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.agora = QUARTA_COMUM
        rodar(em=cls.agora)
        cls.loja = Loja.objects.get(slug='dalaran')

    def test_mesa_da_historia_tormenta_na_quinta_com_2_vagas_e_15_reais(self):
        mesa = Mesa.objects.get(loja=self.loja, jogo__slug='tormenta20', inicio__gt=self.agora)
        inicio = timezone.localtime(mesa.inicio)
        self.assertEqual((inicio.weekday(), inicio.hour), (3, 19))  # quinta, 19h
        self.assertEqual(mesa.vagas_restantes, 2)
        self.assertEqual(mesa.custo_por_pessoa(entrando=True), Decimal('15.00'))  # 3h × R$20 = R$60, ÷ 4 com quem entrar
        self.assertEqual(mesa.custo_dividido_por(5), Decimal('12.00'))            # cheia: o número da proposta para a loja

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

    def test_tudo_cabe_no_horario_da_loja(self):
        # A Dalaran fecha às 22h durante a semana e às 20h no sábado: uma mesa até 23h saltaria aos olhos do dono.
        for item in [*Mesa.objects.filter(loja=self.loja), *EventoLoja.objects.filter(loja=self.loja)]:
            with self.subTest(item.titulo):
                inicio, fim = timezone.localtime(item.inicio), timezone.localtime(item.fim)
                abre, fecha = ABERTA[inicio.weekday()]
                self.assertEqual(inicio.date(), fim.date())
                self.assertTrue(abre <= f'{inicio:%H:%M}' and f'{fim:%H:%M}' <= fecha, f'{inicio:%a %H:%M}–{fim:%H:%M}')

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
    """Os insights do painel (M5) contam a história de cada organizador nas últimas 4 semanas."""

    @classmethod
    def setUpTestData(cls):
        rodar(em=QUARTA_COMUM)
        cls.loja = Loja.objects.get(slug='dalaran')
        cls.painel = painel_da_loja(cls.loja, periodo_por_semanas('4'), agora=QUARTA_COMUM)

    def organizador(self, username):
        return next(o for o in self.painel.organizadores if o.pessoa.username == username)

    def jogo(self, slug):
        return next(item for item in self.painel.jogos if item.jogo.slug == slug)

    def test_oito_semanas_de_historico_que_crescem(self):
        mais_antiga = Mesa.objects.filter(loja=self.loja).order_by('inicio').first()
        self.assertGreater(QUARTA_COMUM - mais_antiga.inicio, timedelta(weeks=7))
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
        aviso, = self.painel.ao_mesmo_tempo
        self.assertEqual((aviso.jogo.slug, aviso.mesas, timezone.localtime(aviso.quando).weekday()), ('catan', 2, 3))

    def test_tem_quem_volta_e_clientes_frequentes(self):
        frequencia = self.painel.frequencia
        self.assertGreater(frequencia.voltaram, frequencia.pessoas / 2)
        self.assertEqual(len(frequencia.frequentes), 5)
        primeira = self.painel.primeira_visita
        self.assertGreater(primeira.voltaram, primeira.pessoas / 2)
        self.assertLess(primeira.voltaram, primeira.pessoas)
        self.assertLessEqual(frequencia.frequentes[0].dias, 12)  # realista: até 3 dias por semana


class FestasDeFimDeAnoTests(TestCase):
    """A loja não abre em 24, 25 e 31/12 nem em 1º/1: a mesa muda para o dia aberto mais perto.

    A apresentação deve ser em janeiro ou fevereiro de 2027, e as 8 semanas de
    histórico passam pelas festas: o painel mostraria mesas na noite de Natal.
    """

    def datas(self, hoje, dia, semanas_atras, inicio='19:00', fim='22:00'):
        sessao = Sessao(dia, semanas_atras, inicio, fim, 'catan', 'Catan', 'larissa.costa', vagas=3, confirmados=1)
        return datas_da_sessao(hoje, sessao)

    def test_fora_das_festas_a_data_e_uma_so(self):
        self.assertEqual(self.datas(date(2027, 1, 12), 'qui', 1), [date(2027, 1, 7)])

    def test_a_mesa_da_vespera_vai_para_o_dia_anterior(self):
        hoje = date(2027, 1, 12)
        self.assertEqual(self.datas(hoje, 'qui', 3)[0], date(2026, 12, 23))  # era quinta, 24/12
        self.assertEqual(self.datas(hoje, 'qui', 2)[0], date(2026, 12, 30))  # era quinta, 31/12

    def test_a_mesa_da_noite_de_natal_nao_cabe_no_sabado(self):
        # Era sexta, 25/12. Sábado, 26, está mais perto, mas a loja fecha às 20h.
        hoje = date(2027, 1, 12)
        self.assertEqual(self.datas(hoje, 'sex', 3)[0], date(2026, 12, 23))
        self.assertEqual(self.datas(hoje, 'sex', 3, '15:00', '18:00')[0], date(2026, 12, 26))

    def test_uma_mesa_da_agenda_nao_volta_para_hoje_nem_passa_dos_7_dias(self):
        self.assertEqual(self.datas(date(2026, 12, 23), 'qui', 0)[0], date(2026, 12, 28))
        self.assertEqual(self.datas(date(2026, 12, 18), 'sex', 0)[0], date(2026, 12, 23))

    def test_a_agenda_na_vespera_de_natal(self):
        agora = datetime(2026, 12, 23, 15, 0, tzinfo=FUSO)
        rodar(em=agora)
        loja = Loja.objects.get(slug='dalaran')
        self.assertFalse(any(fechada(dia_do_inicio(mesa)) for mesa in loja.mesas.all()))
        self.assertFalse(loja.eventos.filter(fim__gt=agora).exists())  # os lugares ficam para as mesas que mudaram de dia
        na_agenda = [item.mesa for dia in agenda_da_loja(loja, agora=agora) for item in dia.itens]
        self.assertEqual(len(na_agenda), 8)
        self.assertLessEqual(pico_de_ocupacao(loja, agora).lugares, loja.lugares)

    def test_a_historia_vale_em_qualquer_dia_de_janeiro(self):
        """Uma semana inteira de apresentações possíveis, com as festas dentro das últimas 4 semanas."""
        for dia in range(11, 18):
            agora = datetime(2027, 1, dia, 15, 0, tzinfo=FUSO)
            with self.subTest(f'{agora:%a %d/%m}'):
                rodar('--recriar', em=agora)
                loja = Loja.objects.get(slug='dalaran')
                self.assertEqual(loja.mesas.count(), len(PROGRAMACAO))
                self.assertFalse(any(fechada(dia_do_inicio(mesa)) for mesa in loja.mesas.all()))
                painel = painel_da_loja(loja, periodo_por_semanas('4'), agora=agora)
                fila, novas, _, publico = [destaque.frase for destaque in painel.destaques]
                self.assertIn('ficaram de fora das mesas de Catan', fila)
                self.assertIn('pessoas novas nas mesas de Bruno A.', novas)
                self.assertIn('3 vezes ou mais. Público para', publico)
                self.assertTrue(painel.variacoes['horas'].subiu)
                # O painel abre nos 7 dias: a última semana é a mais cheia, e o Bruno também lidera nela.
                semana = painel_da_loja(loja, periodo_por_semanas('1'), agora=agora)
                self.assertTrue(semana.variacoes['horas'].subiu)
                self.assertIn('pessoas novas nas mesas de Bruno A.', semana.destaques[1].frase)


class TextosDosJogosTests(TestCase):
    """A descrição e as tags dos jogos de exemplo (2026-12-28)."""

    def test_todo_jogo_do_acervo_tem_os_dois_e_valem(self):
        rodar()
        jogos = Jogo.objects.filter(nas_lojas__loja__slug='dalaran')
        self.assertEqual(jogos.count(), 15)
        for jogo in jogos:
            with self.subTest(jogo.nome):
                self.assertTrue(jogo.descricao and jogo.tags)
                jogo.full_clean()
        # Cada tag tem o que mostrar no filtro.
        self.assertEqual({tag for jogo in jogos for tag in jogo.tags}, set(Jogo.Tag.values))

    def test_o_inicio_do_servidor_completa_e_nao_apaga_o_que_foi_escrito(self):
        rodar()
        Jogo.objects.update(descricao='', tags=[])
        Jogo.objects.filter(slug='azul').update(descricao='Escrita no admin.')
        rodar('--se-vazio')
        azul, catan = Jogo.objects.get(slug='azul'), Jogo.objects.get(slug='catan')
        self.assertEqual(azul.descricao, 'Escrita no admin.')
        self.assertTrue(azul.tags and catan.descricao and catan.tags)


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

    def test_so_quem_organiza_tem_celular_e_o_numero_nao_existe(self):
        """O DDD 00 não é de ninguém: o próprio site o recusaria num formulário."""
        rodar()
        organizadores = set(Mesa.objects.values_list('organizador__username', flat=True))
        com_celular = get_user_model().objects.exclude(celular='')
        self.assertEqual(set(com_celular.values_list('username', flat=True)), organizadores)
        self.assertEqual(set(com_celular.values_list('celular', flat=True)), {CELULAR_DE_EXEMPLO})
        with self.assertRaises(ValidationError):
            normalizar(CELULAR_DE_EXEMPLO)

    def test_o_inicio_do_servidor_da_o_celular_que_falta(self):
        rodar()
        get_user_model().objects.update(celular='')
        rodar('--se-vazio')
        self.assertEqual(get_user_model().objects.exclude(celular='').count(),
                         Mesa.objects.values('organizador').distinct().count())

    def test_a_equipe_ve_falar_com_quem_organiza_nas_mesas_de_exemplo(self):
        rodar()
        self.client.force_login(get_user_model().objects.get(username='equipe.dalaran'))
        mesas = Mesa.objects.filter(status=Mesa.Status.ABERTA, inicio__gt=timezone.now())
        self.assertTrue(mesas)
        for mesa in mesas:
            with self.subTest(mesa.titulo):
                self.assertContains(self.client.get(mesa.get_absolute_url()), 'Falar com quem organiza')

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
