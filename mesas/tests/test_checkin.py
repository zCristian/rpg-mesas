"""Testes do check-in, a confirmação de presença pelo QR da mesa (services.py, M4).

Os exemplos são os combinados em 2026-12-22 e 2026-12-27 (nota 05 do vault). A
mesa padrão é quinta, 10/12, das 19h às 23h: o check-in abre às 18h30 (30 min
antes), junto com a trava de saída, e vai até 22h59.
"""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser

from mesas import services
from mesas.models import Inscricao, Loja, LojaMembro, Mesa
from mesas.services import Acao, MinhaMesa, OperacaoRecusada

from .base import ANTES, LojaTestCase, as_


class CheckinTestCase(LojaTestCase):
    def setUp(self):
        self.mesa = self.criar_mesa(as_(19), as_(23), vagas=4)
        self.ana, self.beto = self.pessoa('ana'), self.pessoa('beto')
        for pessoa in (self.ana, self.beto):
            services.entrar_na_mesa(self.mesa, pessoa, agora=ANTES)

    def pessoa(self, nome):
        return get_user_model().objects.get_or_create(username=nome)[0]

    def checkin(self, pessoa, agora, mesa=None, token=None):
        mesa = mesa or self.mesa
        return services.fazer_checkin(mesa, pessoa, token or mesa.checkin_token, agora=agora)

    def recusa(self, pessoa, agora, **extra):
        with self.assertRaises(OperacaoRecusada) as recusa:
            self.checkin(pessoa, agora, **extra)
        return recusa.exception.code, recusa.exception.messages[0]


class JanelaDoCheckinTests(CheckinTestCase):
    def test_abre_as_18h30_e_vale_ate_22h59(self):
        self.assertEqual(self.recusa(self.ana, as_(18, 29)),
                         ('cedo', 'O check-in abre às 18h30.'))
        inscricao, novo = self.checkin(self.ana, as_(18, 30))
        self.assertTrue(novo)
        self.assertEqual(inscricao.checkin_em, as_(18, 30))
        self.assertTrue(self.checkin(self.beto, as_(22, 59))[1])

    def test_as_23h_a_mesa_acabou(self):
        self.assertEqual(self.recusa(self.ana, as_(23)),
                         ('encerrada', 'Esta mesa já acabou: o check-in fecha no fim da mesa.'))

    def test_em_outro_dia_diz_o_dia(self):
        self.assertEqual(self.recusa(self.ana, ANTES)[1],
                         'O check-in abre no dia 10/12, às 18h30.')

    def test_ler_de_novo_nao_muda_o_horario(self):
        self.checkin(self.ana, as_(18, 52))
        inscricao, novo = self.checkin(self.ana, as_(20))
        self.assertFalse(novo)
        self.assertEqual(inscricao.checkin_em, as_(18, 52))
        # Depois do fim, ainda mostra o que está registrado (e não "a mesa acabou").
        self.assertEqual(self.checkin(self.ana, as_(23, 30))[0].checkin_em, as_(18, 52))


class QuemFazCheckinTests(CheckinTestCase):
    def test_so_quem_tem_lugar_na_mesa(self):
        lotada = self.criar_mesa(as_(19), as_(23), vagas=1, loja=self.loja, titulo='Lotada')
        caio, duda = self.pessoa('caio'), self.pessoa('duda')
        services.entrar_na_mesa(lotada, caio, agora=ANTES)
        services.entrar_na_mesa(lotada, duda, agora=ANTES)  # vai para a espera
        self.assertEqual(self.recusa(duda, as_(19), mesa=lotada), ('espera', services.CHECKIN_SO_COM_LUGAR))
        self.assertTrue(self.checkin(caio, as_(19), mesa=lotada)[1])

    def test_quem_nao_esta_ou_saiu(self):
        self.assertEqual(self.recusa(self.pessoa('zeca'), as_(19)), ('nao_inscrito', 'Você não está nesta mesa.'))
        services.sair_da_mesa(self.mesa, self.beto, agora=ANTES)
        self.assertEqual(self.recusa(self.beto, as_(19))[0], 'nao_inscrito')

    def test_quem_organiza_mostra_o_qr_e_nao_faz_checkin(self):
        self.assertEqual(self.recusa(self.mestre, as_(19)),
                         ('organizador', 'Você organiza esta mesa: o check-in é dos jogadores.'))

    def test_qr_de_outra_mesa_nao_serve(self):
        outra = self.criar_mesa(as_(9), as_(12), titulo='Outra')
        self.assertEqual(self.recusa(self.ana, as_(19), token=outra.checkin_token)[0], 'token_invalido')
        self.assertIsNone(Inscricao.objects.get(mesa=self.mesa, usuario=self.ana).checkin_em)

    def test_mesa_cancelada(self):
        services.cancelar_mesa(self.mesa, self.mestre, agora=ANTES)
        self.assertEqual(self.recusa(self.ana, as_(19)), ('cancelada', 'Esta mesa foi cancelada.'))


class DepoisDoCheckinTests(CheckinTestCase):
    def test_quem_fez_checkin_nao_sai_mais(self):
        # Às 18h30 abre o check-in e fecha a saída: a recusa diz o motivo de cada um.
        self.checkin(self.ana, as_(18, 30))
        with self.assertRaisesMessage(OperacaoRecusada, services.SAIDA_DEPOIS_DO_CHECKIN):
            services.sair_da_mesa(self.mesa, self.ana, agora=as_(18, 40))
        with self.assertRaisesMessage(OperacaoRecusada, services.SAIDA_FECHADA):
            services.sair_da_mesa(self.mesa, self.beto, agora=as_(18, 40))

    def test_quem_organiza_ainda_cancela_e_o_checkin_fica_no_historico(self):
        self.checkin(self.ana, as_(18, 35))
        services.cancelar_mesa(self.mesa, self.mestre, agora=as_(18, 45))
        self.assertEqual(Inscricao.objects.get(mesa=self.mesa, usuario=self.ana).checkin_em, as_(18, 35))


class CheckinNaPaginaTests(CheckinTestCase):
    """O que a página da mesa e "Minhas mesas" mostram do check-in."""

    def ver(self, pessoa, agora):
        mesa = Mesa.objects.com_contagens().get(pk=self.mesa.pk)
        return services.participacao_na_mesa(mesa, pessoa, services.estado_da_mesa(mesa, agora=agora), agora=agora)

    def test_o_checkin_abre_quando_o_sair_some(self):
        antes = self.ver(self.ana, as_(18, 29))
        self.assertEqual((antes.checkin_aberto, antes.acao), (False, Acao.SAIR))
        aberto = self.ver(self.ana, as_(18, 30))
        self.assertEqual((aberto.checkin_aberto, aberto.acao, aberto.aviso), (True, None, services.SAIDA_FECHADA))
        self.checkin(self.ana, as_(18, 45))
        depois = self.ver(self.ana, as_(18, 50))
        self.assertEqual((depois.checkin_em, depois.acao, depois.aviso), (as_(18, 45), None, ''))
        self.assertFalse(self.ver(AnonymousUser(), as_(23)).checkin_aberto)

    def test_minhas_mesas_guarda_o_checkin(self):
        self.checkin(self.ana, as_(18, 52))
        proximas, _, _ = services.mesas_da_pessoa(self.ana, agora=as_(20))
        self.assertEqual(proximas, [MinhaMesa(self.mesa, 'confirmado', checkin_em=as_(18, 52))])
        _, _, passadas = services.mesas_da_pessoa(self.ana, agora=as_(23, 30))
        self.assertEqual(passadas[0].checkin_em, as_(18, 52))
        _, _, passadas_do_beto = services.mesas_da_pessoa(self.beto, agora=as_(23, 30))
        self.assertIsNone(passadas_do_beto[0].checkin_em)  # a página diz "Sem check-in"


class QuemVeOQrTests(CheckinTestCase):
    """Só a equipe da loja vê o QR; quem organiza e os jogadores, não (decisão de 2026-12-23)."""

    def ve_o_qr(self, pessoa, agora=as_(19)):
        return CheckinNaPaginaTests.ver(self, pessoa, agora).pode_mostrar_qr

    def test_a_equipe_ve_e_quem_organiza_e_os_jogadores_nao(self):
        equipe, dono = self.pessoa('equipe'), self.pessoa('dono')
        LojaMembro.objects.create(loja=self.loja, usuario=equipe, papel=LojaMembro.Papel.EQUIPE)
        LojaMembro.objects.create(loja=self.loja, usuario=dono, papel=LojaMembro.Papel.DONO)
        admin = get_user_model().objects.create(username='admin', is_superuser=True)
        for pessoa in (equipe, dono, admin):
            self.assertTrue(self.ve_o_qr(pessoa), pessoa)
        for pessoa in (self.mestre, self.ana, self.pessoa('zeca'), AnonymousUser()):
            self.assertFalse(self.ve_o_qr(pessoa), pessoa)

    def test_quem_organiza_e_e_da_equipe_ve(self):
        LojaMembro.objects.create(loja=self.loja, usuario=self.mestre)
        self.assertTrue(self.ve_o_qr(self.mestre))

    def test_equipe_de_outra_loja_nao_ve(self):
        outra = Loja.objects.create(nome='Outra', slug='outra', endereco='Rua', cidade='Joinville', lugares=10,
                                    modelo_cobranca=Loja.ModeloCobranca.CONSUMO)
        de_fora = self.pessoa('de.fora')
        LojaMembro.objects.create(loja=outra, usuario=de_fora)
        self.assertFalse(self.ve_o_qr(de_fora))

    def test_o_botao_aparece_ate_o_fim_da_mesa(self):
        equipe = self.pessoa('equipe')
        LojaMembro.objects.create(loja=self.loja, usuario=equipe)
        self.assertTrue(self.ve_o_qr(equipe, ANTES))  # dá para imprimir antes
        self.assertTrue(self.ve_o_qr(equipe, as_(22, 59)))
        self.assertFalse(self.ve_o_qr(equipe, as_(23)))
