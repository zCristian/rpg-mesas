"""Testes das vagas disponíveis e da agenda da loja (services.py).

Decisões de 2026-12-22 (nota "05 - Cuidados e decisões" do vault):
- a página mostra as vagas que a pessoa conseguiria de fato: o menor entre as
  vagas da mesa e os lugares livres da loja no horário;
- a agenda vai de agora até o fim do 7º dia, por dia; mesa em andamento
  fica até acabar; cancelada não aparece; o filtro de tipo não tira eventos.
"""

from datetime import datetime, timedelta

from mesas.models import Mesa
from mesas.services import Situacao, agenda_da_loja, estado_da_mesa

from .base import ANTES, FUSO, LojaTestCase, as_


class EstadoDaMesaTests(LojaTestCase):
    def test_exemplo_da_decisao_a_loja_limita_as_vagas_da_mesa(self):
        # Loja com 20 lugares; sábado 14h–18h o torneio usa 12; D&D às 15h com
        # 4 pessoas; a Tormenta das 15h às 19h tem 4 vagas e 1 inscrito (ocupa 2).
        # Pico: 12 + 4 + 2 = 18 → sobram 2 → "2 vagas", não 3.
        self.loja.lugares = 20
        self.loja.save()
        self.criar_evento(as_(14), as_(18), lugares=12)
        self.criar_mesa(as_(15), as_(19), confirmados=3, titulo='D&D')
        tormenta = self.criar_mesa(as_(15), as_(19), confirmados=1, vagas=4, titulo='Tormenta')

        estado = estado_da_mesa(tormenta, agora=ANTES)
        self.assertEqual(estado.situacao, Situacao.VAGAS)
        self.assertEqual(estado.vagas, 2)

    def test_loja_vazia_mostra_as_vagas_da_propria_mesa(self):
        mesa = self.criar_mesa(as_(19), as_(23), confirmados=1, vagas=4)
        self.assertEqual(estado_da_mesa(mesa, agora=ANTES).vagas, 3)

    def test_mesa_com_vaga_e_loja_cheia(self):
        # Loja de 12: evento com 11 + o organizador da mesa = 12.
        self.criar_evento(as_(14), as_(18), lugares=11)
        mesa = self.criar_mesa(as_(15), as_(19), vagas=4)
        estado = estado_da_mesa(mesa, agora=ANTES)
        self.assertEqual((estado.situacao, estado.vagas), (Situacao.LOJA_CHEIA, 0))

    def test_evento_que_acaba_quando_a_mesa_comeca_nao_tira_lugar(self):
        # Intervalos semiabertos: o evento [14h, 18h) não cruza a mesa [18h, 22h).
        self.criar_evento(as_(14), as_(18), lugares=12)
        mesa = self.criar_mesa(as_(18), as_(22), vagas=4)
        self.assertEqual(estado_da_mesa(mesa, agora=ANTES).vagas, 4)

    def test_mesa_lotada_mostra_a_espera(self):
        mesa = self.criar_mesa(as_(19), as_(23), confirmados=2, espera=1, vagas=2)
        estado = estado_da_mesa(mesa, agora=ANTES)
        self.assertEqual((estado.situacao, estado.vagas, estado.espera), (Situacao.LOTADA, 0, 1))

    def test_mesa_lotada_numa_loja_cheia_conta_como_lotada(self):
        self.criar_evento(as_(19), as_(23), lugares=9)
        mesa = self.criar_mesa(as_(19), as_(23), confirmados=2, vagas=2)  # 9 + 3 = 12
        self.assertEqual(estado_da_mesa(mesa, agora=ANTES).situacao, Situacao.LOTADA)

    def test_situacoes_pelo_relogio_e_cancelada(self):
        mesa = self.criar_mesa(as_(19), as_(23), vagas=4)
        self.assertEqual(estado_da_mesa(mesa, agora=as_(18, 59)).situacao, Situacao.VAGAS)
        self.assertEqual(estado_da_mesa(mesa, agora=as_(19)).situacao, Situacao.ANDAMENTO)
        self.assertEqual(estado_da_mesa(mesa, agora=as_(23)).situacao, Situacao.ENCERRADA)
        mesa.status = Mesa.Status.CANCELADA
        self.assertEqual(estado_da_mesa(mesa, agora=ANTES).situacao, Situacao.CANCELADA)


class AgendaDaLojaTests(LojaTestCase):
    # "Agora" dos testes da agenda: terça, 08/12/2026, 15h. A janela vai até a
    # meia-noite que fecha a terça seguinte (15/12), ou seja, até 16/12 00h.
    AGORA = datetime(2026, 12, 8, 15, 0, tzinfo=FUSO)

    def dia(self, d, hora, minuto=0):
        return datetime(2026, 12, d, hora, minuto, tzinfo=FUSO)

    def titulos(self, agenda):
        return [i.mesa.titulo if i.mesa else i.evento.titulo for dia in agenda for i in dia.itens]

    def test_janela_vai_de_agora_ate_o_fim_do_setimo_dia(self):
        self.criar_mesa(self.dia(8, 10), self.dia(8, 14), titulo='Já acabou')
        self.criar_mesa(self.dia(15, 23), self.dia(16, 2), titulo='Dia 7, 23h')
        self.criar_mesa(self.dia(16, 0), self.dia(16, 3), titulo='Dia 8, meia-noite')
        self.assertEqual(self.titulos(agenda_da_loja(self.loja, agora=self.AGORA)), ['Dia 7, 23h'])

    def test_cancelada_nao_aparece_e_em_andamento_aparece_ate_acabar(self):
        self.criar_mesa(self.dia(9, 19), self.dia(9, 23), titulo='Cancelada', status=Mesa.Status.CANCELADA)
        self.criar_mesa(self.dia(8, 14), self.dia(8, 18), titulo='Acontecendo')
        agenda = agenda_da_loja(self.loja, agora=self.AGORA)
        self.assertEqual(self.titulos(agenda), ['Acontecendo'])
        self.assertEqual(agenda[0].itens[0].estado.situacao, Situacao.ANDAMENTO)

    def test_mesa_que_comecou_ontem_e_continua_aparece_em_hoje(self):
        self.criar_mesa(self.dia(7, 22), self.dia(8, 16), titulo='Maratona')
        agenda = agenda_da_loja(self.loja, agora=self.AGORA)
        self.assertEqual(agenda[0].data, self.AGORA.date())

    def test_dias_sao_os_do_fuso_da_loja(self):
        # 22h30 em São Paulo já é 01h30 do dia seguinte em UTC.
        self.criar_mesa(self.dia(10, 22, 30), self.dia(11, 1), titulo='Noite')
        agenda = agenda_da_loja(self.loja, agora=self.AGORA)
        self.assertEqual(agenda[0].data, self.dia(10, 0).date())

    def test_agrupa_por_dia_sem_dias_vazios_e_evento_antes_da_mesa_no_mesmo_horario(self):
        self.criar_mesa(self.dia(10, 19), self.dia(10, 23), titulo='Quinta')
        self.criar_mesa(self.dia(12, 14), self.dia(12, 18), titulo='Sábado')
        self.criar_evento(self.dia(12, 14), self.dia(12, 18), lugares=0, titulo='Torneio')
        agenda = agenda_da_loja(self.loja, agora=self.AGORA)
        self.assertEqual([d.data.day for d in agenda], [10, 12])
        self.assertEqual(self.titulos(agenda), ['Quinta', 'Torneio', 'Sábado'])

    def test_filtro_de_tipo_tira_mesas_mas_mantem_eventos_e_a_ocupacao(self):
        # A mesa de tabuleiro some da lista, mas continua ocupando a loja:
        # 10 pessoas no Catan + 1 organizador da Tormenta = 11 de 12.
        self.criar_mesa(self.dia(10, 19), self.dia(10, 23), titulo='Catan', jogo=self.catan, confirmados=9)
        self.criar_mesa(self.dia(10, 19), self.dia(10, 23), titulo='Tormenta', vagas=4)
        self.criar_evento(self.dia(11, 19), self.dia(11, 22), lugares=0, titulo='Lançamentos')
        agenda = agenda_da_loja(self.loja, tipo='rpg', agora=self.AGORA)
        self.assertEqual(self.titulos(agenda), ['Tormenta', 'Lançamentos'])
        self.assertEqual(agenda[0].itens[0].estado.vagas, 1)

    def test_evento_que_comeca_quando_a_mesa_acaba_nao_tira_lugar_dela(self):
        # A agenda busca os ocupantes até o fim da última mesa da semana (a de
        # sábado), então o evento das 23h de quinta está na lista; mas
        # [23h, 2h) não cruza a mesa [19h, 23h).
        self.criar_mesa(self.dia(10, 19), self.dia(10, 23), titulo='Tormenta', vagas=4)
        self.criar_evento(self.dia(10, 23), self.dia(11, 2), lugares=12, titulo='Madrugada')
        self.criar_mesa(self.dia(12, 19), self.dia(12, 23), titulo='Sábado')
        agenda = agenda_da_loja(self.loja, agora=self.AGORA)
        self.assertEqual(agenda[0].itens[0].estado.vagas, 4)

    def test_numero_de_consultas_nao_cresce_com_as_mesas(self):
        for d in (9, 10, 11, 12, 13):
            self.criar_mesa(self.dia(d, 19), self.dia(d, 23), confirmados=2, espera=1)
        # mesas da agenda + eventos + ocupantes (mesas e eventos) + horário da loja (semana e datas): 6, com 5 ou 50 mesas.
        with self.assertNumQueries(6):
            agenda = agenda_da_loja(self.loja, agora=self.AGORA)
            [i.estado for d in agenda for i in d.itens]
        # Com login, mais uma: em quais delas a pessoa tem lugar (o preço muda para quem está na mesa).
        with self.assertNumQueries(7):
            agenda_da_loja(self.loja, agora=self.AGORA, usuario=self.jogadores[0])
