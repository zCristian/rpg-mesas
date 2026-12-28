"""A área da loja: o horário, fechar datas e cancelar várias mesas (exemplos combinados em 2026-12-25).

A semana da Dalaran: segunda a sexta 14h–22h, sábado 10h–20h, domingo 14h–20h.
Janeiro de 2027: 12/1 é terça, 15/1 é sexta, 16/1 é sábado, 17/1 é domingo.
"""

from datetime import date, datetime, time, timedelta
from unittest import mock
from urllib.parse import unquote

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from mesas import horarios, services
from mesas.models import DataDiferente, HorarioDaSemana, Inscricao, LojaMembro, Mesa
from mesas.services import OperacaoRecusada

from .base import FUSO, LojaTestCase, assert_pedaco
from .test_paginas import HTMX

SEMANA = {**dict.fromkeys(range(5), (time(14), time(22))), 5: (time(10), time(20)), 6: (time(14), time(20))}
AGORA = datetime(2027, 1, 11, 12, tzinfo=FUSO)  # segunda
SEXTA, SABADO, DOMINGO = date(2027, 1, 15), date(2027, 1, 16), date(2027, 1, 17)
Tipo = DataDiferente.Tipo


def em(dia, hora, minuto=0):
    return datetime(2027, 1, dia, hora, minuto, tzinfo=FUSO)


class AreaTestCase(LojaTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        User = get_user_model()
        cls.dono = User.objects.create(username='dono', first_name='Dora')
        cls.runa = User.objects.create(username='runa', first_name='Runa')
        LojaMembro.objects.create(loja=cls.loja, usuario=cls.dono, papel=LojaMembro.Papel.DONO)
        LojaMembro.objects.create(loja=cls.loja, usuario=cls.runa, papel=LojaMembro.Papel.EQUIPE)
        for dia, (abre, fecha) in SEMANA.items():
            HorarioDaSemana.objects.create(loja=cls.loja, dia=dia, abre=abre, fecha=fecha)

    def data(self, tipo=Tipo.FECHADA, de=SEXTA, ate=None, das=None, as_=None, motivo='', gravar=False):
        diferente = DataDiferente(loja=self.loja, tipo=tipo, de=de, ate=ate or de, motivo=motivo,
                                  das=das and time(das), as_horas=as_ and time(as_))
        if gravar:
            diferente.save()
        return diferente

    def motivo(self, inicio, fim):
        return services.fora_do_horario(self.loja, inicio, fim)

    def cancelada(self, mesa):
        mesa.refresh_from_db()
        return mesa.status == Mesa.Status.CANCELADA


class HorarioTests(AreaTestCase):
    def test_a_mesa_precisa_caber_inteira(self):
        self.assertEqual(self.motivo(em(12, 19), em(12, 22)), '')
        self.assertEqual(self.motivo(em(12, 20), em(12, 23)), 'A loja fecha às 22h na terça.')
        self.assertEqual(self.motivo(em(17, 18), em(17, 21)), 'A loja fecha às 20h no domingo.')
        self.assertEqual(self.motivo(em(12, 13), em(12, 16)), 'A loja abre às 14h na terça.')

    def test_criar_mesa_recusa_e_diz_por_que(self):
        with self.assertRaisesMessage(OperacaoRecusada, 'A loja fecha às 20h no domingo.') as recusa:
            services.criar_mesa(organizador=self.mestre, loja=self.loja, jogo=self.jogo, titulo='Tarde', vagas=4,
                                inicio=em(17, 18), fim=em(17, 21), celular='5547988887777', agora=AGORA)
        self.assertEqual(recusa.exception.code, 'loja_fechada')

    def test_loja_sem_horario_cadastrado_nao_tem_limite(self):
        self.loja.horarios.all().delete()
        self.assertEqual(self.motivo(em(12, 22), em(13, 4)), '')

    def test_o_dia_que_falta_na_semana_e_fechado(self):
        self.loja.horarios.filter(dia=0).delete()
        self.assertEqual(self.motivo(em(18, 19), em(18, 22)), 'A loja não abre na segunda.')

    def test_ferias_e_depois_volta_sozinha(self):
        self.data(de=date(2026, 12, 24), ate=date(2027, 1, 3), motivo='Férias', gravar=True)
        self.assertEqual(self.motivo(em(3, 15), em(3, 18)), 'A loja não abre no domingo, 03/01: Férias.')
        self.assertEqual(self.motivo(em(4, 15), em(4, 18)), '')

    def test_fechada_uma_parte(self):
        self.data(Tipo.PARTE, das=18, as_=22, gravar=True)
        self.assertEqual(self.motivo(em(15, 15), em(15, 18)), '')
        self.assertEqual(self.motivo(em(15, 16), em(15, 19)), 'A loja fecha às 18h na sexta, 15/01.')

    def test_fechada_no_meio_do_dia(self):
        self.data(Tipo.PARTE, das=16, as_=18, motivo='Reunião', gravar=True)
        self.assertEqual(self.motivo(em(15, 15), em(15, 17)), 'A loja fecha das 16h às 18h na sexta, 15/01: Reunião.')
        self.assertEqual(self.motivo(em(15, 18), em(15, 21)), '')

    def test_aberta_em_outro_horario(self):
        self.data(Tipo.OUTRO, SABADO, das=10, as_=23, gravar=True)
        self.assertEqual(self.motivo(em(16, 20), em(16, 23)), '')
        self.assertEqual(self.motivo(em(23, 20), em(23, 23)), 'A loja fecha às 20h no sábado.')

    def test_a_ultima_mudanca_vale(self):
        self.data(gravar=True)
        self.data(Tipo.OUTRO, das=14, as_=18, gravar=True)
        self.assertEqual(self.motivo(em(15, 15), em(15, 18)), '')

    def test_loja_que_fecha_depois_da_meia_noite(self):
        self.data(Tipo.OUTRO, SABADO, das=18, as_=2, gravar=True)
        self.assertEqual(self.motivo(em(16, 22), em(17, 2)), '')
        self.assertEqual(self.motivo(em(17, 0), em(17, 2)), '')
        self.assertNotEqual(self.motivo(em(16, 22), em(17, 3)), '')

    def test_semana_agrupada(self):
        self.assertEqual(horarios.semana_agrupada(self.loja),
                         [('Segunda a sexta', '14h–22h'), ('Sábado', '10h–20h'), ('Domingo', '14h–20h')])

    def test_a_agenda_avisa_o_dia_fechado(self):
        self.data(motivo='Falta de luz', gravar=True)
        agenda = services.agenda_da_loja(self.loja, agora=AGORA)
        self.assertEqual([(d.data, d.itens, d.avisos) for d in agenda],
                         [(SEXTA, (), (horarios.Aviso('Loja fechada', 'Falta de luz'),))])


class FecharTests(AreaTestCase):
    def setUp(self):
        self.tarde = self.criar_mesa(em(15, 14), em(15, 17), confirmados=3)
        self.cruza = self.criar_mesa(em(15, 16), em(15, 19), confirmados=2)
        self.noite = self.criar_mesa(em(15, 19), em(15, 22), confirmados=1)
        self.sabado = self.criar_mesa(em(16, 14), em(16, 17))

    def atingidas(self, *args, **kwargs):
        return [i.mesa for i in services.mesas_atingidas(self.data(*args, **kwargs), agora=AGORA)]

    def test_quais_mesas_ficam_no_caminho(self):
        self.assertEqual(self.atingidas(), [self.tarde, self.cruza, self.noite])
        self.assertEqual(self.atingidas(Tipo.PARTE, das=18, as_=22), [self.cruza, self.noite])
        self.assertEqual(self.atingidas(Tipo.OUTRO, das=14, as_=19), [self.noite])
        self.assertEqual(self.atingidas(ate=SABADO), [self.tarde, self.cruza, self.noite, self.sabado])

    def fechar(self, cancelar, vistas=None, usuario=None, **kwargs):
        todas = [self.tarde, self.cruza, self.noite]
        return services.mudar_data(self.data(motivo='Falta de luz', **kwargs), usuario or self.runa,
                                   cancelar=[m.pk for m in cancelar],
                                   vistas=[m.pk for m in (todas if vistas is None else vistas)], agora=AGORA)

    def test_fecha_cancela_as_marcadas_e_mantem_a_desmarcada(self):
        self.assertEqual(self.fechar([self.cruza, self.noite]), [self.cruza, self.noite])
        self.assertTrue(self.cancelada(self.noite))
        self.assertEqual((self.noite.cancelada_pela_loja, self.noite.motivo_do_cancelamento), (True, 'Falta de luz'))
        self.assertFalse(self.cancelada(self.tarde))
        self.assertNotEqual(self.motivo(em(15, 14), em(15, 17)), '')

    def test_mesa_que_apareceu_no_meio_tempo_recusa_tudo(self):
        with self.assertRaises(OperacaoRecusada) as recusa:
            self.fechar([self.tarde, self.cruza], vistas=[self.tarde, self.cruza])
        self.assertEqual(recusa.exception.code, 'mesa_nova')
        self.assertFalse(DataDiferente.objects.exists())
        self.assertFalse(self.cancelada(self.tarde))

    def test_nao_cancela_mesa_de_fora_do_que_fecha(self):
        self.fechar([self.noite, self.sabado])
        self.assertFalse(self.cancelada(self.sabado))

    def test_reabrir_nao_traz_de_volta(self):
        self.fechar([self.noite])
        services.remover_data(DataDiferente.objects.get(), self.runa, agora=AGORA)
        self.assertTrue(self.cancelada(self.noite))
        self.assertEqual(self.motivo(em(15, 19), em(15, 22)), '')

    def test_tirar_o_horario_maior_avisa_a_mesa_que_sobrou(self):
        maior = self.data(Tipo.OUTRO, SABADO, das=10, as_=23, gravar=True)
        ate_as_23 = self.criar_mesa(em(16, 20), em(16, 23))
        self.assertEqual(services.remover_data(maior, self.runa, agora=AGORA), [ate_as_23])
        self.assertFalse(self.cancelada(ate_as_23))

    def test_so_a_equipe_fecha(self):
        with self.assertRaisesMessage(OperacaoRecusada, 'Só a equipe'):
            self.fechar([], usuario=self.mestre)


class CancelarVariasTests(AreaTestCase):
    def cancelar(self, *mesas, agora=AGORA, usuario=None):
        return services.cancelar_mesas(self.loja, [m.pk for m in mesas], usuario or self.runa, agora=agora)

    def test_a_espera_nao_sobe_para_mesa_que_tambem_vai_ser_cancelada(self):
        # A loja (12 lugares) está cheia às 19h: 6 + 6. A espera das duas só poderia subir se a outra saísse.
        a = self.criar_mesa(em(15, 19), em(15, 22), confirmados=5, espera=1, vagas=6)
        b = self.criar_mesa(em(15, 19), em(15, 22), confirmados=0, vagas=6)
        espera = Inscricao.objects.create(mesa=b, usuario=self.jogadores[7], status=Inscricao.Status.ESPERA)
        self.cancelar(a, b)
        espera.refresh_from_db()
        self.assertEqual(espera.status, Inscricao.Status.ESPERA)
        self.assertEqual(a.inscricoes.filter(status=Inscricao.Status.ESPERA).count(), 1)

    def test_a_espera_de_outra_mesa_sobe(self):
        cheia = self.criar_mesa(em(15, 19), em(15, 22), confirmados=10)
        fica = self.criar_mesa(em(15, 19), em(15, 22))
        espera = Inscricao.objects.create(mesa=fica, usuario=self.jogadores[11], status=Inscricao.Status.ESPERA)
        self.cancelar(cheia)
        espera.refresh_from_db()
        self.assertEqual(espera.status, Inscricao.Status.CONFIRMADO)

    def test_com_checkin_nao_cancela_nenhuma(self):
        jogando = self.criar_mesa(em(15, 14), em(15, 17), confirmados=1)
        jogando.inscricoes.update(checkin_em=em(15, 14))
        noite = self.criar_mesa(em(15, 19), em(15, 22))
        with self.assertRaisesMessage(OperacaoRecusada, 'Nenhuma mesa foi cancelada.'):
            self.cancelar(jogando, noite, agora=em(15, 15))
        self.assertFalse(self.cancelada(noite))

    def test_comecou_sem_checkin_pode(self):
        mesa = self.criar_mesa(em(15, 14), em(15, 17), confirmados=1)
        self.cancelar(mesa, agora=em(15, 14, 30))
        self.assertTrue(self.cancelada(mesa))

    def test_so_a_equipe_desta_loja(self):
        mesa = self.criar_mesa(em(15, 19), em(15, 22))
        with self.assertRaisesMessage(OperacaoRecusada, 'Só a equipe'):
            self.cancelar(mesa, usuario=self.mestre)


class SemanaTests(AreaTestCase):
    def test_so_o_dono_muda(self):
        with self.assertRaisesMessage(OperacaoRecusada, 'Só o dono'):
            services.mudar_semana(self.loja, SEMANA, self.runa, agora=AGORA)

    def test_muda_e_diz_quais_ficaram_fora_sem_cancelar(self):
        noite = self.criar_mesa(em(15, 19), em(15, 22))
        self.criar_mesa(em(15, 14), em(15, 17))
        fora = services.mudar_semana(self.loja, SEMANA | {4: (time(14), time(20))}, self.dono, agora=AGORA)
        self.assertEqual(fora, [noite])
        self.assertFalse(self.cancelada(noite))

    def test_precisa_abrir_um_dia(self):
        with self.assertRaisesMessage(OperacaoRecusada, 'pelo menos um dia'):
            services.mudar_semana(self.loja, {}, self.dono, agora=AGORA)
        self.assertEqual(self.loja.horarios.count(), 7)


class PaginaTestCase(AreaTestCase):
    def setUp(self):
        relogio = mock.patch('django.utils.timezone.now', return_value=AGORA)
        relogio.start()
        self.addCleanup(relogio.stop)
        self.client.force_login(self.runa)
        self.noite = self.criar_mesa(em(15, 19), em(15, 22), confirmados=3, titulo='Noite')

    def url(self, nome, **kwargs):
        return reverse(f'mesas:{nome}', kwargs={'slug': 'dalaran', **kwargs})

    def dados(self, **mudar):
        return {'de': '2027-01-15', 'ate': '', 'tipo': 'fechada', 'motivo': 'Falta de luz',
                'mesas': [self.noite.pk], 'vistas': [self.noite.pk]} | mudar


class PaginasDaLojaTests(PaginaTestCase):
    def test_so_a_equipe_entra(self):
        paginas = [self.url('dias'), self.url('dia', data=SEXTA), self.url('fechar'), self.url('ajustes'), self.url('semana')]
        for pagina in paginas[:-1]:
            self.assertEqual(self.client.get(pagina).status_code, 200, pagina)
        self.assertEqual(self.client.get(paginas[-1]).status_code, 403)  # a semana é só do dono
        self.client.force_login(self.mestre)
        for pagina in paginas:
            self.assertEqual(self.client.get(pagina).status_code, 403, pagina)
        self.client.logout()
        self.assertEqual(self.client.get(paginas[0]).status_code, 302)

    def test_cada_tela_volta_para_a_de_onde_a_pessoa_veio(self):
        self.data(gravar=True)
        dia, fechar, ajustes = self.url('dia', data=SEXTA), self.url('fechar'), self.url('ajustes')
        painel = self.url('painel')
        for tela, volta, texto in [
            (self.url('dias'), painel, 'Painel da loja'),
            (ajustes, painel, 'Painel da loja'),
            (dia, self.url('dias'), 'Dias e mesas'),
            (f'{dia}?de=ajustes', ajustes, 'Ajustes'),
            (f'{fechar}?dia=2027-01-15', dia, 'Sexta, 15/01'),
            (fechar, ajustes, 'Ajustes'),
        ]:
            with self.subTest(tela):
                self.assertContains(self.client.get(tela), f'<a class="voltar" href="{volta}">← {texto}</a>', html=True)
        self.assertContains(self.client.get(ajustes), f'href="{dia}?de=ajustes"')

    def test_os_dias_em_poucas_consultas(self):
        with self.assertNumQueries(4):
            dias = services.dias_da_equipe(self.loja, 30)
        self.assertEqual((len(dias), len(dias[4].mesas), dias[4].mesas[0].pessoas), (31, 1, 4))
        # Escala das 10h (sábado) às 22h: a mesa das 19h começa em 9/12 da barra.
        self.assertEqual((dias[4].ocupado[0].esquerda, dias[4].ocupado[0].largura), ('75.00', '25.00'))

    def test_mesas_no_mesmo_horario_dividem_a_altura(self):
        self.criar_mesa(em(15, 18), em(15, 21))
        self.criar_mesa(em(15, 14), em(15, 17))
        self.assertEqual([(f.topo, f.altura) for f in services.dias_da_equipe(self.loja)[4].ocupado],
                         [('0.00', '100.00'), ('0.00', '50.00'), ('50.00', '50.00')])

    def test_a_mesa_mantida_num_dia_fechado_diz_que_esta_fora_do_horario(self):
        url = self.url('dia', data=SEXTA)
        self.assertNotContains(self.client.get(url), 'Fora do horário da loja.')
        self.data(gravar=True)
        self.assertContains(self.client.get(url), 'Fora do horário da loja.', count=1)

    def test_dia_que_passou_ou_nao_existe(self):
        self.assertEqual(self.client.get(self.url('dia', data=date(2027, 1, 10))).status_code, 404)
        self.assertEqual(self.client.get('/l/dalaran/dias/2027-02-31/').status_code, 404)

    def test_cancelar_as_marcadas(self):
        url = self.url('dia', data=SEXTA)
        resposta = self.client.post(url, {'mesas': [self.noite.pk]}, headers=HTMX)
        self.assertEqual(resposta['HX-Redirect'], self.url('avisar') + '?dia=2027-01-15')
        self.assertTrue(self.cancelada(self.noite))
        self.assertContains(self.client.get(url), 'Canceladas pela loja')

    def test_a_lista_muda_com_a_data(self):
        resposta = self.client.get(self.url('fechar'), {'de': '2027-01-15', 'tipo': 'parte', 'das': '18:00', 'as_horas': '22:00'},
                                   headers=HTMX)
        assert_pedaco(self, resposta, '<div id="atingidas" data-acao="Fechar" data-pergunta="Fechar sexta, 15/01, das 18h às 22h?">')
        self.assertContains(resposta, f'name="mesas" value="{self.noite.pk}" data-pessoas="4" checked')

    def test_fechar_pela_tela(self):
        resposta = self.client.post(self.url('fechar'), self.dados(), follow=True)
        self.assertContains(resposta, 'Loja fechada na sexta, 15/01. 1 mesa cancelada.')
        self.assertContains(resposta, 'Avise quem ia jogar')
        self.assertContains(self.client.get(self.loja.get_absolute_url()),
                            '<p class="aviso-da-loja"><strong>Loja fechada</strong> · Falta de luz</p>', html=True)
        self.assertContains(self.client.get(self.noite.get_absolute_url()), 'cancelada pela loja: Falta de luz.')

    def test_recusa_volta_com_a_mesa_nova_marcada_e_a_mantida_desmarcada(self):
        nova = self.criar_mesa(em(15, 14), em(15, 17))
        resposta = self.client.post(self.url('fechar'), self.dados(mesas=[]), headers=HTMX)
        assert_pedaco(self, resposta, '<form id="form-fechar"')
        self.assertContains(resposta, 'Apareceu outra mesa')
        self.assertContains(resposta, f'value="{nova.pk}" data-pessoas="1" checked')
        self.assertNotContains(resposta, f'value="{self.noite.pk}" data-pessoas="4" checked')

    def test_erros_no_campo(self):
        form = self.client.post(self.url('fechar'), self.dados(ate='2027-01-14')).context['form']
        self.assertFormError(form, 'ate', 'Escolha um dia depois do primeiro.')
        form = self.client.post(self.url('fechar'), self.dados(tipo='parte', das='18:00', as_horas='18:00')).context['form']
        self.assertFormError(form, 'as_horas', 'Escolha outra hora.')
        self.assertFalse(DataDiferente.objects.exists())

    def test_no_dia_fechado_a_tela_oferece_abrir_e_nao_fechar(self):
        self.data(gravar=True)
        resposta = self.client.get(self.url('dia', data=SEXTA))
        self.assertNotContains(resposta, 'Fechar ou mudar o horário')
        self.assertContains(resposta, '<button type="submit" class="btn btn-primary w-100">Reabrir a loja</button>', html=True)
        self.assertContains(resposta, 'Abrir em outro horário')
        form = self.client.get(self.url('fechar') + '?dia=2027-01-15').context['form']
        self.assertEqual((form['tipo'].value(), form['das'].value(), form['as_horas'].value()), ('outro', '14:00', '22:00'))

    def test_no_dia_em_que_a_loja_nao_abre_da_para_abrir_so_nele(self):
        self.loja.horarios.filter(dia=6).delete()
        resposta = self.client.get(self.url('dia', data=DOMINGO))
        self.assertContains(resposta, 'Abrir nesse dia')
        self.assertNotContains(resposta, 'Reabrir a loja')

    def test_reabrir_pela_tela(self):
        diferente = self.data(gravar=True)
        self.assertContains(self.client.get(self.url('dia', data=SEXTA)), 'Reabrir a loja</button>')
        self.client.post(self.url('remover_data', pk=diferente.pk))
        self.assertFalse(DataDiferente.objects.exists())

    def test_o_dono_muda_a_semana(self):
        self.client.force_login(self.dono)
        dados = {f'aberta_{d}': 'on' for d in range(6)}
        dados |= {f'abre_{d}': '14:00' for d in range(7)} | {f'fecha_{d}': '21:00' for d in range(7)}
        resposta = self.client.post(self.url('semana'), dados, follow=True)
        self.assertContains(resposta, '1 mesa ficou fora do horário e continua na agenda: Sex 15/01, 19h, Tormenta20: Noite.')
        self.assertContains(resposta, 'Segunda a sábado')
        self.assertFalse(self.loja.horarios.filter(dia=6).exists())

    def test_criar_mesa_so_oferece_quando_a_loja_abre(self):
        self.data(de=date(2027, 1, 12), gravar=True)  # amanhã
        resposta = self.client.get(reverse('mesas:criar_mesa') + '?loja=dalaran')
        self.assertEqual(resposta.context['form']['dia'].value(), date(2027, 1, 13))
        opcoes = resposta.context['abertas'][self.loja.pk]
        self.assertEqual((opcoes['2027-01-12'], opcoes['2027-01-16']), ([], [[600, 1200]]))

    def test_criar_mesa_tem_o_calendario_depois_de_quem_fecha_os_dias(self):
        resposta = self.client.get(reverse('mesas:criar_mesa') + '?loja=dalaran')
        self.assertContains(resposta, 'id="id_dia_calendario"', count=1)
        self.assertContains(resposta, '<select name="dia"', count=1)  # sem JavaScript, vale a lista
        html = resposta.content.decode()
        self.assertLess(html.index('js/horarios.js'), html.index('js/calendario.js'))

    def test_no_domingo_criar_mesa_sugere_17h(self):
        with mock.patch('django.utils.timezone.now', return_value=em(16, 12)):
            form = self.client.get(reverse('mesas:criar_mesa') + '?loja=dalaran').context['form']
        self.assertEqual((form['dia'].value(), form['horario'].value()), (DOMINGO, '17:00'))

    def test_a_estimativa_avisa_antes_de_enviar(self):
        resposta = self.client.get(reverse('mesas:estimativa_da_mesa'), {
            'loja': self.loja.pk, 'vagas': 4, 'duracao': 180, 'dia': '2027-01-17', 'horario': '18:00'}, headers=HTMX)
        self.assertContains(resposta, 'A loja fecha às 20h no domingo.')


class AvisarTests(PaginaTestCase):
    """A mesa da noite tem 3 confirmados e 1 na espera; dois deles deixaram o celular."""

    def setUp(self):
        super().setUp()
        self.com, self.sem, self.outro = self.jogadores[:3]
        self.espera = self.jogadores[4]
        Inscricao.objects.create(mesa=self.noite, usuario=self.espera, status=Inscricao.Status.ESPERA)
        for pessoa in (self.com, self.espera):
            type(pessoa).objects.filter(pk=pessoa.pk).update(first_name='Bia', celular='5547999998888')

    def fechar(self):
        self.client.post(self.url('fechar'), self.dados())

    def avisar(self, pessoa, mesa=None):
        return self.client.get(self.url('avisar_pessoa', mesa=(mesa or self.noite).pk, pessoa=pessoa.pk))

    def test_a_lista_tem_todo_mundo_e_nao_mostra_o_numero(self):
        self.fechar()
        resposta = self.client.get(self.url('avisar'))
        self.assertContains(resposta, '0 de 2 avisados · 3 sem celular')  # quem organiza, 3 confirmados e 1 na espera
        self.assertContains(resposta, 'Sem celular', count=3)
        self.assertContains(resposta, 'na espera')
        self.assertNotContains(resposta, '99999')
        self.assertContains(self.client.get(self.url('painel')), 'Avisar 2 pessoas de mesa cancelada')

    def test_um_toque_abre_a_conversa_com_o_texto_e_marca(self):
        self.fechar()
        for _ in range(2):  # tocar de novo não conta duas vezes
            resposta = self.avisar(self.com)
        self.assertTrue(resposta['Location'].startswith('https://wa.me/5547999998888?text='))
        self.assertIn('Oi, Bia! Aqui é da Dalaran. A mesa *Tormenta20: Noite*, de sexta, 15/01, às 19h, foi cancelada: Falta de luz.',
                      unquote(resposta['Location']))
        lista = self.client.get(self.url('avisar'), headers=HTMX)
        assert_pedaco(self, lista, '<div id="lista"')
        self.assertContains(lista, '1 de 2 avisados')
        self.assertContains(lista, '✓ Avisado', count=1)

    def test_a_loja_so_chega_ao_celular_de_quem_perdeu_a_mesa(self):
        self.assertEqual(self.avisar(self.com).status_code, 404)  # a mesa não foi cancelada
        self.fechar()
        self.assertEqual(self.avisar(self.sem).status_code, 404)  # não deixou o celular
        de_fora = self.jogadores[8]
        type(de_fora).objects.filter(pk=de_fora.pk).update(celular='5547911112222')
        self.assertEqual(self.avisar(de_fora).status_code, 404)
        self.client.force_login(self.mestre)
        self.assertEqual(self.avisar(self.com).status_code, 403)

    def test_sem_nenhum_celular_sobra_o_grupo(self):
        type(self.com).objects.update(celular='')
        self.fechar()
        resposta = self.client.get(self.url('avisar'))
        self.assertContains(resposta, 'Ninguém deixou o celular.')
        self.assertIn('• Sex 15/01, 19h, *Tormenta20: Noite*: Falta de luz', unquote(resposta.context['link_do_grupo']))

    def test_passado_o_horario_some(self):
        self.fechar()
        self.assertEqual(len(services.mesas_para_avisar(self.loja, agora=em(15, 21))), 1)
        self.assertEqual(services.mesas_para_avisar(self.loja, agora=em(15, 22)), [])

    def test_quem_cancelou_foi_quem_organiza_a_loja_nao_ve_o_celular(self):
        services.cancelar_mesa(self.noite, self.mestre, agora=AGORA)
        self.assertEqual(services.mesas_para_avisar(self.loja, agora=AGORA), [])

    def test_a_lista_em_poucas_consultas(self):
        self.criar_mesa(em(15, 14), em(15, 17), confirmados=2)
        self.client.post(self.url('dia', data=SEXTA), {'mesas': [m.pk for m in Mesa.objects.all()]})
        with self.assertNumQueries(3):  # mesas, avisos e inscrições, com as pessoas
            services.mesas_para_avisar(self.loja, agora=AGORA)


class FalarComQuemOrganizaTests(PaginaTestCase):
    """Enquanto a mesa está marcada, a equipe chama quem organiza (2026-12-27)."""

    BOTAO = 'Falar com quem organiza'

    def setUp(self):
        super().setUp()
        type(self.mestre).objects.filter(pk=self.mestre.pk).update(first_name='Bruno', celular='5547999998888')
        self.endereco = reverse('mesas:falar_com_quem_organiza', args=[self.noite.pk])

    def chamar(self):
        return self.client.get(self.endereco)

    def test_a_equipe_abre_a_conversa_e_o_numero_nao_aparece_na_pagina(self):
        pagina = self.client.get(self.noite.get_absolute_url())
        self.assertContains(pagina, self.BOTAO)
        self.assertNotContains(pagina, '99999')
        destino = self.chamar()['Location']
        self.assertTrue(destino.startswith('https://wa.me/5547999998888?text='))
        self.assertIn('Oi, Bruno! Aqui é da Dalaran, sobre a sua mesa *Tormenta20: Noite*, de sexta, 15/01, às 19h.', unquote(destino))

    def test_ninguem_mais_chega_ao_numero(self):
        for pessoa in (self.jogadores[0], self.mestre):
            self.client.force_login(pessoa)
            self.assertNotContains(self.client.get(self.noite.get_absolute_url()), self.BOTAO)
            self.assertEqual(self.chamar().status_code, 403)
        self.client.logout()
        self.assertEqual(self.chamar().status_code, 302)

    def test_so_enquanto_a_mesa_esta_marcada(self):
        with mock.patch('django.utils.timezone.now', return_value=em(15, 22)):
            self.assertEqual(self.chamar().status_code, 404)
        services.cancelar_mesa(self.noite, self.mestre, agora=AGORA)
        self.assertEqual(self.chamar().status_code, 404)

    def test_sem_celular_nao_ha_botao(self):
        type(self.mestre).objects.filter(pk=self.mestre.pk).update(celular='')
        self.assertNotContains(self.client.get(self.noite.get_absolute_url()), self.BOTAO)
        self.assertEqual(self.chamar().status_code, 404)


class PedirCelularTests(AreaTestCase):
    PERGUNTA = 'Quer um aviso se a loja cancelar?'

    def setUp(self):
        relogio = mock.patch('django.utils.timezone.now', return_value=AGORA)
        relogio.start()
        self.addCleanup(relogio.stop)
        self.mesa = self.criar_mesa(em(15, 19), em(15, 22))
        self.outra = self.criar_mesa(em(16, 14), em(16, 17))
        self.ana = self.jogadores[0]
        self.client.force_login(self.ana)

    def entrar(self, mesa):
        return self.client.post(reverse('mesas:entrar', args=[mesa.pk]), headers=HTMX)

    def responder(self, **dados):
        return self.client.post(reverse('mesas:celular', args=[self.mesa.pk]), dados, headers=HTMX)

    def test_so_pergunta_depois_de_entrar(self):
        self.assertNotContains(self.client.get(self.mesa.get_absolute_url()), self.PERGUNTA)
        self.assertContains(self.entrar(self.mesa), self.PERGUNTA)

    def test_quem_cria_tambem(self):
        self.client.force_login(self.mestre)
        self.assertContains(self.client.get(self.mesa.get_absolute_url()), self.PERGUNTA)

    def test_guarda_e_nao_pergunta_mais(self):
        self.entrar(self.mesa)
        resposta = self.responder(celular='(47) 99999-8888')
        assert_pedaco(self, resposta, '<div id="mesa-corpo">')
        self.assertContains(resposta, 'ela avisa você no WhatsApp')
        self.assertNotContains(self.entrar(self.outra), self.PERGUNTA)
        self.ana.refresh_from_db()
        self.assertEqual(self.ana.celular, '5547999998888')

    def test_agora_nao_vale_para_as_proximas(self):
        self.entrar(self.mesa)
        self.assertNotContains(self.responder(acao='agora_nao'), self.PERGUNTA)
        self.assertNotContains(self.entrar(self.outra), self.PERGUNTA)
        self.ana.refresh_from_db()
        self.assertEqual(self.ana.celular, '')

    def test_numero_errado_diz_como_escrever(self):
        self.entrar(self.mesa)
        resposta = self.responder(celular='99999-8888')
        self.assertContains(resposta, 'Escreva o DDD e o número, como (47) 99999-9999.')
        self.assertContains(resposta, 'value="99999-8888"')

    def test_ninguem_ve_o_celular_na_pagina_da_mesa(self):
        self.entrar(self.mesa)
        self.responder(celular='(47) 99999-8888')
        self.client.logout()
        self.assertNotContains(self.client.get(self.mesa.get_absolute_url()), '8888')
