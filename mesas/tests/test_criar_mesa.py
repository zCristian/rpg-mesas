"""Testes da página de criar mesa: formulário, erros no campo certo e a estimativa ao vivo.

As regras em si (futuro, 30 dias, conflito, loja cheia) são do services.criar_mesa
e estão em test_participacao.py; aqui fica o caminho pela tela.

Cenário (test_paginas.PaginasTestCase): loja de 20 lugares; amanhã às 19h, a
Tormenta (4 vagas, 2 confirmados: ocupa 3) e a Catan (ocupa 1) → 16 livres.
"""

from datetime import datetime, time, timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from mesas.models import EventoLoja, Mesa

from .base import assert_pedaco
from .test_paginas import HTMX, PaginasTestCase, amanha_as


class CriarMesaTestCase(PaginasTestCase):
    def setUp(self):
        self.caio = get_user_model().objects.create(username='caio', first_name='Caio', last_name='Souza', celular='5547988887777')
        self.client.force_login(self.caio)

    def dados(self, **mudar):
        dados = {
            'loja': self.loja.pk, 'jogo': self.tormenta.pk, 'titulo': 'Tormenta20: a cripta',
            'dia': (timezone.localdate() + timedelta(days=2)).isoformat(), 'horario': '19:00',
            'duracao': 240, 'vagas': 4, 'nivel': Mesa.Nivel.TODOS, 'descricao': '',
        }
        return dados | mudar

    def criar(self, **mudar):
        return self.client.post(reverse('mesas:criar_mesa'), self.dados(**mudar))

    def estimativa(self, **mudar):
        return self.client.get(reverse('mesas:estimativa_da_mesa'), self.dados(**mudar), headers=HTMX)


class CelularParaCriarTests(CriarMesaTestCase):
    """Quem cria a mesa deixa o celular, uma vez só (2026-12-27)."""

    def setUp(self):
        super().setUp()
        self.caio.celular = ''
        self.caio.save()

    def test_pede_so_a_quem_nao_deixou(self):
        url = reverse('mesas:criar_mesa')
        self.assertContains(self.client.get(url), 'Seu celular')
        self.assertFalse(self.criar().context['form'].is_valid())
        self.assertFalse(Mesa.objects.filter(organizador=self.caio).exists())
        self.assertRedirects(self.criar(celular='(47) 99999-8888'), Mesa.objects.get(organizador=self.caio).get_absolute_url())
        self.caio.refresh_from_db()
        self.assertEqual((self.caio.celular, self.caio.celular_respondido), ('5547999998888', True))
        self.assertNotContains(self.client.get(url), 'Seu celular')

    def test_numero_errado_diz_como_escrever(self):
        self.assertFormError(self.criar(celular='99999-8888').context['form'], 'celular',
                             'Escreva o DDD e o número, como (47) 99999-9999.')

    def test_mesa_recusada_nao_guarda_o_numero(self):
        self.criar(celular='(47) 99999-8888', vagas=50)
        self.caio.refresh_from_db()
        self.assertEqual(self.caio.celular, '')

    def test_o_numero_nao_vai_no_endereco_da_estimativa(self):
        self.assertContains(self.client.get(reverse('mesas:criar_mesa')), 'hx-params="not celular"')


class LimiteDeQuemENovoNaTelaTests(CriarMesaTestCase):
    def test_a_tela_avisa_antes_de_preencher_e_o_envio_recusa(self):
        for dias in (2, 3):
            self.assertEqual(self.criar(dia=(timezone.localdate() + timedelta(days=dias)).isoformat()).status_code, 302)
        resposta = self.client.get(reverse('mesas:criar_mesa'))
        self.assertContains(resposta, 'Você já tem 2 mesas marcadas. Depois que a primeira acontecer, dá para marcar mais.')
        self.assertNotContains(resposta, 'class="formulario"')
        recusada = self.criar(dia=(timezone.localdate() + timedelta(days=4)).isoformat())
        self.assertContains(recusada, 'Você já tem 2 mesas marcadas.')
        self.assertContains(recusada, 'class="formulario"')  # sem perder o que escreveu
        self.assertEqual(Mesa.objects.filter(organizador=self.caio).count(), 2)


class CriarMesaTests(CriarMesaTestCase):
    def test_pede_login_e_volta_para_o_formulario(self):
        self.client.logout()
        resposta = self.client.get(reverse('mesas:criar_mesa') + '?loja=dalaran')
        self.assertRedirects(resposta, reverse('account_login') + '?next=/criar-mesa/%3Floja%3Ddalaran',
                             fetch_redirect_response=False)

    def test_atalhos_no_topo_e_na_agenda_da_loja(self):
        resposta = self.client.get(self.url_loja())
        self.assertContains(resposta, '<a class="btn btn-primary btn-sm" href="/criar-mesa/?loja=dalaran">Criar mesa aqui</a>', html=True)
        self.assertContains(resposta, '<a class="barra-criar" href="/criar-mesa/">Criar mesa</a>', html=True)

    def test_a_barra_mostra_que_ja_esta_em_criar_mesa(self):
        resposta = self.client.get(reverse('mesas:criar_mesa'))
        self.assertContains(resposta, '<a class="barra-criar" href="/criar-mesa/" aria-current="page">Criar mesa</a>', html=True)

    def test_a_marca_encolhe_so_para_quem_entrou_e_guarda_o_nome(self):
        nome = '<span class="barra-marca-nome">Vai Rolar</span>'
        resposta = self.client.get(self.url_loja())
        self.assertContains(resposta, 'barra-marca-curta')
        self.assertContains(resposta, nome, html=True)
        self.client.logout()
        resposta = self.client.get(self.url_loja())
        self.assertNotContains(resposta, 'barra-marca-curta')
        self.assertContains(resposta, nome, html=True)

    def test_formulario_ja_mostra_o_custo_com_os_valores_iniciais(self):
        resposta = self.client.get(reverse('mesas:criar_mesa') + '?loja=dalaran')
        self.assertContains(resposta, '<option value="{}" selected>Dalaran Games</option>'.format(self.loja.pk), html=True)
        self.assertContains(resposta, 'Com a mesa cheia, cada pessoa paga <strong>R$\u00a012</strong>')

    def test_a_mesa_sugerida_termina_as_22h(self):
        # Das 19h às 22h: com 4h, a sugestão passava do fechamento da loja (decisão de 2026-12-23).
        resposta = self.client.get(reverse('mesas:criar_mesa') + '?loja=dalaran')
        self.assertContains(resposta, '<option value="19:00" selected>19h</option>', html=True)
        self.assertContains(resposta, '<option value="180" selected>3h</option>', html=True)

    def test_cria_publica_e_leva_para_a_mesa(self):
        resposta = self.criar()
        mesa = Mesa.objects.get(titulo='Tormenta20: a cripta')
        self.assertRedirects(resposta, mesa.get_absolute_url(), fetch_redirect_response=False)
        self.assertEqual(mesa.organizador, self.caio)
        self.assertEqual(mesa.status, Mesa.Status.ABERTA)
        inicio = timezone.localtime(mesa.inicio)
        self.assertEqual((inicio.date(), inicio.hour, inicio.minute), (timezone.localdate() + timedelta(days=2), 19, 0))
        self.assertEqual(mesa.duracao, timedelta(hours=4))
        self.assertContains(self.client.get(mesa.get_absolute_url()), 'Mesa criada!')

    def test_a_mesa_pode_passar_da_meia_noite(self):
        self.criar(horario='22:30', duracao=240)
        mesa = Mesa.objects.get(titulo='Tormenta20: a cripta')
        fim = timezone.localtime(mesa.fim)
        self.assertEqual((fim.date(), fim.hour, fim.minute), (timezone.localdate() + timedelta(days=3), 2, 30))

    def test_duracao_so_em_horas_cheias(self):
        # A loja cobra por hora: 3h30 pagariam 4h (decisão de 2026-12-23). O início pode ser 19h30.
        form = self.criar(duracao=210).context['form']
        self.assertEqual([rotulo for _, rotulo in form.fields['duracao'].choices],
                         ['1h', '2h', '3h', '4h', '5h', '6h', '7h', '8h'])
        self.assertFormError(form, 'duracao', 'Faça uma escolha válida. 210 não é uma das escolhas disponíveis.')

    def test_horario_fora_dos_passos_de_30_min_e_recusado(self):
        self.assertFormError(self.criar(horario='19:15').context['form'], 'horario',
                             'Faça uma escolha válida. 19:15 não é uma das escolhas disponíveis.')

    def test_dia_em_dia_mes_ano_de_hoje_a_30_dias(self):
        hoje = timezone.localdate()
        opcoes = self.client.get(reverse('mesas:criar_mesa')).context['form'].fields['dia'].choices
        self.assertEqual(len(opcoes), 31)
        self.assertEqual(opcoes[0][0], hoje.isoformat())
        self.assertEqual(opcoes[0][1], f'Hoje, {timezone.localdate():%d/%m/%Y}')
        self.assertEqual(opcoes[1][1], f'Amanhã, {timezone.localdate() + timedelta(days=1):%d/%m/%Y}')
        self.assertTrue(opcoes[2][1].endswith(f'{hoje + timedelta(days=2):%d/%m/%Y}'))  # "Quinta, 24/12/2026"
        self.assertEqual(opcoes[-1][0], (hoje + timedelta(days=30)).isoformat())

    def test_ontem_e_daqui_a_31_dias_nem_aparecem(self):
        for dias in (-1, 31):
            dia = (timezone.localdate() + timedelta(days=dias)).isoformat()
            self.assertFormError(self.criar(dia=dia).context['form'], 'dia',
                                 f'Faça uma escolha válida. {dia} não é uma das escolhas disponíveis.')
        self.assertFalse(Mesa.objects.filter(titulo='Tormenta20: a cripta').exists())

    def test_hoje_num_horario_que_ja_passou_da_erro_no_dia(self):
        # Hoje às 20h: marcar para hoje às 19h já é passado (quem recusa é o services.criar_mesa).
        hoje_20h = timezone.make_aware(datetime.combine(timezone.localdate(), time(20)))
        with mock.patch('django.utils.timezone.now', return_value=hoje_20h):
            resposta = self.criar(dia=hoje_20h.date().isoformat(), horario='19:00')
        self.assertFormError(resposta.context['form'], 'dia', 'A mesa precisa começar no futuro.')

    def test_vagas_alem_dos_lugares_da_loja_da_erro_nas_vagas(self):
        form = self.criar(vagas=20).context['form']
        self.assertFormError(form, 'vagas', 'A loja tem 20 lugares: cabem até 19 jogadores, sem contar você.')

    def test_o_erro_diz_o_que_fazer_em_cada_campo(self):
        form = self.criar(jogo='', titulo='', vagas=0).context['form']
        self.assertFormError(form, 'jogo', 'Escolha o jogo.')
        self.assertFormError(form, 'titulo', 'Dê um título para a mesa.')
        self.assertFormError(form, 'vagas', 'A mesa precisa de pelo menos 1 vaga.')
        self.assertFormError(self.criar(vagas='').context['form'], 'vagas', 'A mesa precisa de pelo menos 1 vaga.')

    def test_titulo_tem_ate_30_caracteres(self):
        # O navegador já para em 30 (maxlength); a regra vale também sem ele.
        self.assertContains(self.client.get(reverse('mesas:criar_mesa')), 'maxlength="30"')
        form = self.criar(titulo='a' * 31).context['form']
        self.assertFormError(form, 'titulo', 'Use até 30 caracteres (agora são 31).')
        self.criar(titulo='  ' + 'a' * 30 + ' ')  # os espaços das pontas não contam
        self.assertTrue(Mesa.objects.filter(titulo='a' * 30).exists())

    def test_palavra_impropria_no_titulo_ou_na_descricao_e_recusada(self):
        antes = Mesa.objects.count()
        for campo in ('titulo', 'descricao'):
            with self.subTest(campo):
                form = self.criar(**{campo: 'Mesa de m3rda'}).context['form']
                self.assertFormError(form, campo, 'Palavras impróprias são proibidas.')
        self.assertEqual(Mesa.objects.count(), antes)

    def test_conflito_de_horario_da_erro_no_horario_uma_vez_so(self):
        Mesa.objects.create(loja=self.loja, jogo=self.catan, organizador=self.caio, vagas=3, titulo='Catan do Caio',
                            inicio=amanha_as(19) + timedelta(days=1), fim=amanha_as(22) + timedelta(days=1))
        resposta = self.criar()
        self.assertFormError(resposta.context['form'], 'horario', [
            f'Você já está na mesa "Catan do Caio" nesse horário ({timezone.localtime(amanha_as(19) + timedelta(days=1)):%d/%m}, 19h–22h).',
        ])
        self.assertContains(resposta, 'Catan do Caio', count=1)  # a caixa da estimativa não repete

    def test_o_erro_e_a_ajuda_estao_ligados_ao_campo(self):
        # O Django aponta o campo para estes ids; sem eles, o leitor de tela não lê o motivo.
        resposta = self.criar(vagas='', titulo='')
        self.assertContains(resposta, 'aria-describedby="id_vagas_helptext id_vagas_error"')
        for id_do_texto in ('id_vagas_helptext', 'id_vagas_error', 'id_titulo_error'):
            with self.subTest(id_do_texto):
                self.assertContains(resposta, f' id="{id_do_texto}"', count=1)


class EstimativaTests(CriarMesaTestCase):
    """A caixa que atualiza enquanto a pessoa preenche (HTMX)."""

    def amanha(self):
        return (timezone.localdate() + timedelta(days=1)).isoformat()

    def test_formulario_recem_aberto_nao_avisa_do_horario_sugerido(self):
        # Caio já tem mesa amanhã às 19h, o dia e o horário que o formulário sugere.
        Mesa.objects.create(loja=self.loja, jogo=self.catan, organizador=self.caio, vagas=3, titulo='Catan do Caio',
                            inicio=amanha_as(19), fim=amanha_as(22))
        aberto = self.client.get(reverse('mesas:criar_mesa') + '?loja=dalaran')
        self.assertContains(aberto, 'cada pessoa paga')
        self.assertNotContains(aberto, 'Catan do Caio')
        # Ao mexer em qualquer campo, o aviso aparece.
        self.assertContains(self.estimativa(dia=self.amanha()), 'Catan do Caio')

    def test_devolve_so_a_caixa(self):
        assert_pedaco(self, self.estimativa(), '<div id="estimativa"')

    def test_custo_acompanha_as_vagas_e_a_duracao(self):
        self.assertContains(self.estimativa(vagas=6), 'Com a mesa cheia, cada pessoa paga <strong>R$\u00a011,43</strong>')
        self.assertContains(self.estimativa(duracao=180), 'Com a mesa cheia, cada pessoa paga <strong>R$\u00a012</strong>')

    def test_vagas_alem_dos_lugares_livres_avisa_a_lista_de_espera(self):
        # Amanhã às 19h: 16 livres; um evento de 13 deixa 3 (você e mais 2).
        EventoLoja.objects.create(loja=self.loja, titulo='Torneio', inicio=amanha_as(18), fim=amanha_as(23), lugares=13)
        resposta = self.estimativa(dia=self.amanha(), vagas=4)
        self.assertContains(resposta, 'Nesse horário a loja tem 3 lugares livres: você e mais 2 jogadores. '
                                      'Quem entrar depois vai para a lista de espera.')
        self.assertNotContains(self.estimativa(dia=self.amanha(), vagas=2), 'lista de espera')

    def test_um_lugar_livre_e_o_de_quem_organiza(self):
        EventoLoja.objects.create(loja=self.loja, titulo='Torneio', inicio=amanha_as(18), fim=amanha_as(23), lugares=15)
        self.assertContains(self.estimativa(dia=self.amanha()),
                            'Nesse horário a loja tem 1 lugar livre: o seu. Quem entrar vai para a lista de espera.')

    def test_loja_cheia(self):
        EventoLoja.objects.create(loja=self.loja, titulo='Torneio', inicio=amanha_as(18), fim=amanha_as(23), lugares=16)
        self.assertContains(self.estimativa(dia=self.amanha()), 'A loja está cheia nesse horário.')

    def test_sem_loja_ou_vagas_nao_estima(self):
        self.assertContains(self.estimativa(vagas=''), 'class="estimativa d-none"')
