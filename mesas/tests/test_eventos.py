"""Os eventos da loja: de um dia ou de toda semana. A semana e as datas são as do test_area_da_loja."""

from datetime import date, time

from django.urls import reverse

from mesas import services
from mesas.models import EventoLoja, Inscricao
from mesas.services import CapacidadeExcedida, OperacaoRecusada

from .test_area_da_loja import AGORA, SEXTA, AreaTestCase, em


class EventosTests(AreaTestCase):
    def evento(self, inicio=None, fim=None, lugares=0):
        return EventoLoja(loja=self.loja, titulo='Torneio', inicio=inicio or em(15, 19), fim=fim or em(15, 22), lugares=lugares)

    def marcar(self, evento=None, quem=None, semanas=1):
        return services.marcar_evento(evento or self.evento(), quem or self.runa, semanas, agora=AGORA)

    def test_um_dia_so(self):
        (evento,), puladas = self.marcar()
        self.assertEqual((evento.inicio, evento.serie, puladas), (em(15, 19), None, []))

    def test_toda_semana_por_4_semanas(self):
        self.marcar(semanas=4)
        eventos = EventoLoja.objects.order_by('inicio')
        self.assertEqual([e.inicio.astimezone().strftime('%d/%m') for e in eventos], ['15/01', '22/01', '29/01', '05/02'])
        self.assertEqual(len({e.serie for e in eventos}), 1)
        linha, = services.eventos_marcados(self.loja, agora=AGORA)
        self.assertEqual((linha.vezes, linha.evento, linha.ultimo), (4, eventos[0], eventos[3]))

    def test_pula_o_feriado(self):
        self.data(de=date(2027, 1, 22), gravar=True)
        marcados, puladas = self.marcar(semanas=4)
        self.assertEqual((len(marcados), puladas), (3, [date(2027, 1, 22)]))

    def test_a_primeira_data_fechada_e_recusada(self):
        self.data(de=SEXTA, motivo='Feriado', gravar=True)
        with self.assertRaisesMessage(OperacaoRecusada, 'A loja não abre na sexta, 15/01: Feriado.'):
            self.marcar(semanas=4)

    def test_nao_cabendo_numa_semana_nao_marca_nenhuma(self):
        self.criar_mesa(em(22, 19), em(22, 22), confirmados=3)  # 4 dos 12 lugares
        with self.assertRaises(CapacidadeExcedida):
            self.marcar(self.evento(lugares=9), semanas=4)
        self.assertFalse(EventoLoja.objects.exists())

    def test_so_a_equipe_e_so_o_futuro(self):
        with self.assertRaises(OperacaoRecusada):
            self.marcar(quem=self.jogadores[0])
        with self.assertRaisesMessage(OperacaoRecusada, 'já passou'):
            self.marcar(self.evento(em(8, 19), em(8, 22)))

    def test_tirar_um_dia_ou_todos_os_que_faltam(self):
        marcados, _ = self.marcar(semanas=4)
        self.assertEqual(services.tirar_evento(marcados[1], self.runa, agora=AGORA), 1)
        # Depois da primeira semana, ela fica: o painel conta que a loja estava ocupada.
        self.assertEqual(services.tirar_evento(marcados[2], self.runa, todos=True, agora=em(16, 12)), 2)
        self.assertEqual(EventoLoja.objects.get(), marcados[0])

    def test_tirar_devolve_os_lugares_a_quem_espera(self):
        self.marcar(self.evento(lugares=11))
        mesa = self.criar_mesa(em(15, 19), em(15, 22), espera=1)
        services.tirar_evento(EventoLoja.objects.get(), self.runa, agora=AGORA)
        self.assertEqual(mesa.inscricoes.get().status, Inscricao.Status.CONFIRMADO)


class TelaDeEventosTests(AreaTestCase):
    def setUp(self):
        self.url = reverse('mesas:eventos', kwargs={'slug': self.loja.slug})
        self.nova = reverse('mesas:marcar_evento', kwargs={'slug': self.loja.slug})

    def enviar(self, **dados):
        form = self.client.get(self.nova).context['form']
        dia = next(valor for _, dias in form.fields['dia'].choices for valor, rotulo in dias[1:] if date.fromisoformat(valor).weekday() == 3)
        return self.client.post(self.nova, {
            'titulo': 'Torneio de Lorcana', 'dia': dia, 'das': '19:00', 'as_horas': '22:00', 'semanas': '4', 'lugares': '6', **dados,
        }, follow=True)

    def test_so_a_equipe(self):
        self.client.force_login(self.jogadores[0])
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.get(self.nova).status_code, 403)

    def test_marcar_ver_e_tirar(self):
        self.client.force_login(self.runa)
        resposta = self.enviar()
        self.assertContains(resposta, 'Torneio de Lorcana: na agenda, em 4 semanas.')
        self.assertContains(resposta, 'Quinta, 19h–22h')
        self.assertContains(resposta, 'ocupa 6 lugares')
        evento = EventoLoja.objects.first()
        self.client.post(reverse('mesas:tirar_evento', args=[self.loja.slug, evento.pk]), {'acao': 'todos'})
        self.assertContains(self.client.get(self.url), 'Nenhum evento marcado.')

    def test_mais_lugares_que_a_loja(self):
        self.client.force_login(self.runa)
        self.assertContains(self.enviar(lugares='13'), 'A loja tem 12 lugares.')

    def test_evento_de_outra_loja_nao_sai(self):
        outra = type(self.loja).objects.create(nome='Outra', slug='outra', endereco='Rua', cidade='Joinville', lugares=5, modelo_cobranca='consumo')
        evento = EventoLoja.objects.create(loja=outra, titulo='Dela', inicio=em(15, 19), fim=em(15, 22))
        self.client.force_login(self.runa)
        self.assertEqual(self.client.post(reverse('mesas:tirar_evento', args=[self.loja.slug, evento.pk])).status_code, 404)
