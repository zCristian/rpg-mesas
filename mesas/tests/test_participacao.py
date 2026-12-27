"""Testes de criar e cancelar mesa, entrar, sair e lista de espera (services.py, M3).

Os exemplos são os combinados nas notas 05 e 10 do vault. A mesa padrão é
quinta, 10/12, das 19h às 23h; a trava (30 min antes) começa às 18h30.
"""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ValidationError

from mesas import services
from mesas.models import Inscricao, Loja, LojaMembro, Mesa
from mesas.services import Acao, OperacaoRecusada

from .base import ANTES, LojaTestCase, as_


class ParticipacaoTestCase(LojaTestCase):
    """Loja com 12 lugares; pessoas novas a cada teste (sem cruzar com os jogadores da base)."""

    def pessoa(self, nome):
        return get_user_model().objects.get_or_create(username=nome, defaults={'first_name': nome.capitalize()})[0]

    def entrar(self, mesa, *nomes, agora=ANTES):
        return [services.entrar_na_mesa(mesa, self.pessoa(n), agora=agora) for n in nomes]

    def status(self, inscricao):
        inscricao.refresh_from_db()
        return inscricao.status

    def da_equipe(self, nome, loja=None, papel=LojaMembro.Papel.EQUIPE):
        pessoa = self.pessoa(nome)
        LojaMembro.objects.create(loja=loja or self.loja, usuario=pessoa, papel=papel)
        return pessoa


class EntrarTests(ParticipacaoTestCase):
    def test_criterio_do_m3_dois_lotam_e_o_terceiro_vai_para_a_espera(self):
        mesa = self.criar_mesa(as_(19), as_(23), vagas=2)
        ana, beto, caio = self.entrar(mesa, 'ana', 'beto', 'caio')
        self.assertEqual(ana.status, Inscricao.Status.CONFIRMADO)
        self.assertEqual(beto.status, Inscricao.Status.CONFIRMADO)
        self.assertEqual(caio.status, Inscricao.Status.ESPERA)
        self.assertEqual(services.estado_da_mesa(mesa, agora=ANTES).situacao, services.Situacao.LOTADA)

    def test_mesa_com_vaga_mas_loja_cheia_vai_para_a_espera(self):
        # 12 lugares: o torneio usa 10 e a mesa (organizador) 1 → sobra 1.
        self.criar_evento(as_(18), as_(22), lugares=10)
        mesa = self.criar_mesa(as_(19), as_(23), vagas=4)
        ana, beto = self.entrar(mesa, 'ana', 'beto')
        self.assertEqual(ana.status, Inscricao.Status.CONFIRMADO)
        self.assertEqual(beto.status, Inscricao.Status.ESPERA)

    def test_quem_organiza_nao_entra_na_propria_mesa(self):
        mesa = self.criar_mesa(as_(19), as_(23))
        with self.assertRaisesMessage(OperacaoRecusada, 'Você organiza esta mesa'):
            services.entrar_na_mesa(mesa, self.mestre, agora=ANTES)

    def test_nao_entra_duas_vezes(self):
        mesa = self.criar_mesa(as_(19), as_(23))
        ana = self.pessoa('ana')
        services.entrar_na_mesa(mesa, ana, agora=ANTES)
        with self.assertRaisesMessage(OperacaoRecusada, 'Você já está nesta mesa'):
            services.entrar_na_mesa(mesa, ana, agora=ANTES)

    def test_ate_o_inicio(self):
        mesa = self.criar_mesa(as_(19), as_(23))
        services.entrar_na_mesa(mesa, self.pessoa('ana'), agora=as_(18, 59))
        with self.assertRaisesMessage(OperacaoRecusada, 'A mesa já começou'):
            services.entrar_na_mesa(mesa, self.pessoa('beto'), agora=as_(19))

    def test_mesa_cancelada(self):
        mesa = self.criar_mesa(as_(19), as_(23), status=Mesa.Status.CANCELADA)
        with self.assertRaisesMessage(OperacaoRecusada, 'Esta mesa foi cancelada'):
            services.entrar_na_mesa(mesa, self.pessoa('ana'), agora=ANTES)

    def test_depois_da_trava_com_lugar_entra_confirmado(self):
        mesa = self.criar_mesa(as_(19), as_(23), vagas=2)
        (ana,) = self.entrar(mesa, 'ana', agora=as_(18, 45))
        self.assertEqual(ana.status, Inscricao.Status.CONFIRMADO)

    def test_depois_da_trava_sem_lugar_a_espera_esta_fechada(self):
        mesa = self.criar_mesa(as_(19), as_(23), vagas=1)
        self.entrar(mesa, 'ana')
        (beto,) = self.entrar(mesa, 'beto', agora=as_(18, 29))  # antes da trava: espera
        self.assertEqual(beto.status, Inscricao.Status.ESPERA)
        with self.assertRaisesMessage(OperacaoRecusada, 'a lista de espera fechou'):
            self.entrar(mesa, 'caio', agora=as_(18, 30))

    def test_entrar_de_novo_vai_para_o_fim_da_fila(self):
        mesa = self.criar_mesa(as_(19), as_(23), vagas=1)
        self.entrar(mesa, 'ana')
        beto, caio = self.entrar(mesa, 'beto', 'caio')  # os dois na espera, Beto primeiro
        services.sair_da_mesa(mesa, beto.usuario, agora=ANTES)
        de_volta = services.entrar_na_mesa(mesa, beto.usuario, agora=ANTES + timedelta(minutes=5))
        self.assertEqual(de_volta.pk, beto.pk)  # a mesma inscrição, reaproveitada
        self.assertEqual(services.posicao_na_espera(caio), 1)
        self.assertEqual(services.posicao_na_espera(de_volta), 2)

    def test_ninguem_fura_a_fila(self):
        # Ana espera por lugar na loja. Um lugar abre sem passar por "sair"
        # (o evento foi apagado no admin): quem chega depois não passa na frente.
        evento = self.criar_evento(as_(18), as_(22), lugares=10)
        mesa = self.criar_mesa(as_(19), as_(23), vagas=4)
        self.entrar(mesa, 'zeca')
        (ana,) = self.entrar(mesa, 'ana')
        self.assertEqual(ana.status, Inscricao.Status.ESPERA)
        evento.delete()
        (beto,) = self.entrar(mesa, 'beto', agora=ANTES + timedelta(hours=1))
        self.assertEqual(self.status(ana), Inscricao.Status.CONFIRMADO)
        self.assertEqual(beto.status, Inscricao.Status.CONFIRMADO)  # ainda havia vaga para os dois


class ConflitoDeHorarioTests(ParticipacaoTestCase):
    def test_nao_entra_em_duas_mesas_que_se_cruzam(self):
        tormenta = self.criar_mesa(as_(19), as_(23), titulo='Tormenta')
        catan = self.criar_mesa(as_(20), as_(22), titulo='Catan', jogo=self.catan)
        (ana,) = self.entrar(tormenta, 'ana')
        with self.assertRaisesMessage(OperacaoRecusada, 'Você já está na mesa "Tormenta" nesse horário (10/12, 19h–23h)'):
            services.entrar_na_mesa(catan, ana.usuario, agora=ANTES)

    def test_a_espera_tambem_conta(self):
        tormenta = self.criar_mesa(as_(19), as_(23), vagas=1)
        catan = self.criar_mesa(as_(20), as_(22), jogo=self.catan)
        self.entrar(tormenta, 'zeca')
        (ana,) = self.entrar(tormenta, 'ana')
        self.assertEqual(ana.status, Inscricao.Status.ESPERA)
        with self.assertRaises(OperacaoRecusada):
            services.entrar_na_mesa(catan, ana.usuario, agora=ANTES)

    def test_quem_organiza_uma_mesa_nao_joga_outra_no_horario(self):
        outra = self.criar_mesa(as_(20), as_(22), jogo=self.catan)
        outra.organizador = self.pessoa('larissa')
        outra.save()
        with self.assertRaises(OperacaoRecusada):
            services.entrar_na_mesa(self.criar_mesa(as_(19), as_(23)), outra.organizador, agora=ANTES)

    def test_uma_acaba_quando_a_outra_comeca(self):
        (ana,) = self.entrar(self.criar_mesa(as_(17), as_(19)), 'ana')
        de_noite = services.entrar_na_mesa(self.criar_mesa(as_(19), as_(23)), ana.usuario, agora=ANTES)
        self.assertEqual(de_noite.status, Inscricao.Status.CONFIRMADO)

    def test_mesa_cancelada_libera_o_horario_de_todos(self):
        # Quem tinha lugar, quem estava na fila e quem organizava: todos podem ir para outra mesa.
        tormenta = self.criar_mesa(as_(19), as_(23), vagas=1)
        ana, beto = self.entrar(tormenta, 'ana', 'beto')
        self.assertEqual(self.status(beto), Inscricao.Status.ESPERA)
        larissa = self.pessoa('larissa')
        catan = self.criar_mesa(as_(20), as_(22), jogo=self.catan, vagas=4, organizador=larissa)
        for pessoa in (ana.usuario, beto.usuario, self.mestre):
            with self.assertRaises(OperacaoRecusada):
                services.entrar_na_mesa(catan, pessoa, agora=ANTES)
        services.cancelar_mesa(tormenta, self.mestre, agora=ANTES)
        for pessoa in (ana.usuario, beto.usuario, self.mestre):
            self.assertEqual(services.entrar_na_mesa(catan, pessoa, agora=ANTES).status, Inscricao.Status.CONFIRMADO)

    def test_quem_cancelou_cria_outra_no_mesmo_horario(self):
        tormenta = self.criar_mesa(as_(19), as_(23))
        nova = dict(organizador=self.mestre, loja=self.loja, jogo=self.catan, titulo='Outra',
                    inicio=as_(19), fim=as_(22), vagas=3, celular='5547988887777', agora=ANTES)
        with self.assertRaises(OperacaoRecusada):
            services.criar_mesa(**nova)
        services.cancelar_mesa(tormenta, self.mestre, agora=ANTES)
        self.assertEqual(services.criar_mesa(**nova).status, Mesa.Status.ABERTA)

    def test_quem_saiu_esta_livre(self):
        tormenta = self.criar_mesa(as_(19), as_(23))
        (ana,) = self.entrar(tormenta, 'ana')
        services.sair_da_mesa(tormenta, ana.usuario, agora=ANTES)
        catan = self.criar_mesa(as_(20), as_(22), jogo=self.catan)
        self.assertEqual(services.entrar_na_mesa(catan, ana.usuario, agora=ANTES).status, Inscricao.Status.CONFIRMADO)


class SairTests(ParticipacaoTestCase):
    def test_confirmado_sai_ate_18h29_e_nao_as_18h30(self):
        mesa = self.criar_mesa(as_(19), as_(23))
        ana, beto = self.entrar(mesa, 'ana', 'beto')
        services.sair_da_mesa(mesa, ana.usuario, agora=as_(18, 29) + timedelta(seconds=59))
        self.assertEqual(self.status(ana), Inscricao.Status.CANCELADO)
        with self.assertRaisesMessage(OperacaoRecusada, 'A saída fechou 30 min antes do início'):
            services.sair_da_mesa(mesa, beto.usuario, agora=as_(18, 30))
        self.assertEqual(self.status(beto), Inscricao.Status.CONFIRMADO)

    def test_da_espera_sai_a_qualquer_momento(self):
        mesa = self.criar_mesa(as_(19), as_(23), vagas=1)
        _, beto = self.entrar(mesa, 'ana', 'beto')
        services.sair_da_mesa(mesa, beto.usuario, agora=as_(18, 50))
        self.assertEqual(self.status(beto), Inscricao.Status.CANCELADO)

    def test_quem_nao_esta_na_mesa(self):
        with self.assertRaisesMessage(OperacaoRecusada, 'Você não está nesta mesa'):
            services.sair_da_mesa(self.criar_mesa(as_(19), as_(23)), self.pessoa('ana'), agora=ANTES)

    def test_quem_sai_libera_a_vaga_para_o_primeiro_da_fila(self):
        mesa = self.criar_mesa(as_(19), as_(23), vagas=1)
        ana, beto, caio = self.entrar(mesa, 'ana', 'beto', 'caio')
        services.sair_da_mesa(mesa, ana.usuario, agora=as_(12))
        self.assertEqual(self.status(beto), Inscricao.Status.CONFIRMADO)
        self.assertEqual(self.status(caio), Inscricao.Status.ESPERA)
        self.assertEqual(services.posicao_na_espera(caio), 1)


class PromoverEsperaTests(ParticipacaoTestCase):
    def test_lugar_na_loja_vai_para_quem_chegou_primeiro_e_cabe(self):
        # Loja com 12. Torneio 7 + D&D (organizador + Zeca, lotado) 2 + Tormenta
        # (organizador + Yara + Xavi) 3 = 12: a loja está cheia.
        self.criar_evento(as_(18), as_(23), lugares=7)
        tormenta = self.criar_mesa(as_(19), as_(23), vagas=4, titulo='Tormenta')
        dnd = self.criar_mesa(as_(19), as_(23), vagas=1, titulo='D&D')
        self.entrar(dnd, 'zeca')
        yara, xavi = self.entrar(tormenta, 'yara', 'xavi')
        self.assertEqual(xavi.status, Inscricao.Status.CONFIRMADO)
        (beto,) = self.entrar(dnd, 'beto', agora=as_(9))          # D&D lotado: espera desde 9h
        (ana,) = self.entrar(tormenta, 'ana', agora=as_(10))      # Tormenta com vaga, loja cheia: espera desde 10h
        self.assertEqual((beto.status, ana.status), (Inscricao.Status.ESPERA, Inscricao.Status.ESPERA))

        services.sair_da_mesa(tormenta, yara.usuario, agora=as_(11))  # abre 1 lugar na loja
        self.assertEqual(self.status(beto), Inscricao.Status.ESPERA)       # o D&D continua lotado
        self.assertEqual(self.status(ana), Inscricao.Status.CONFIRMADO)

    def test_espera_congela_na_trava(self):
        # Loja com 12: torneio 10 + mesa (organizador + Ana) 2 = 12; Beto espera lugar na loja.
        evento = self.criar_evento(as_(18), as_(23), lugares=10)
        mesa = self.criar_mesa(as_(19), as_(23), vagas=4)
        _, beto = self.entrar(mesa, 'ana', 'beto')
        self.assertEqual(beto.status, Inscricao.Status.ESPERA)
        evento.delete()  # abre lugar na loja
        # 18h30: a mesa travou, a espera está congelada.
        self.assertEqual(services.promover_espera(self.loja, as_(19), as_(23), agora=as_(18, 30)), [])
        self.assertEqual(self.status(beto), Inscricao.Status.ESPERA)
        # 18h29: ainda sobe.
        self.assertEqual(services.promover_espera(self.loja, as_(19), as_(23), agora=as_(18, 29)), [beto])


class CriarMesaTests(ParticipacaoTestCase):
    def criar(self, inicio=None, fim=None, vagas=4, organizador=None, agora=ANTES, **extra):
        inicio = inicio or as_(19)
        return services.criar_mesa(
            organizador=organizador or self.pessoa('bruno'), loja=self.loja, jogo=self.jogo,
            titulo='Tormenta', inicio=inicio, fim=fim or inicio + timedelta(hours=4), vagas=vagas, agora=agora,
            **{'celular': '5547988887777'} | extra,
        )

    def test_sem_celular_nao_cria(self):
        with self.assertRaises(OperacaoRecusada) as recusa:
            self.criar(celular='')
        self.assertEqual(recusa.exception.code, 'sem_celular')

    def marcar(self, dias, agora=ANTES):
        return self.criar(inicio=as_(19) + timedelta(days=dias), agora=agora)

    def recusa_a_terceira(self, dias=2, agora=ANTES):
        with self.assertRaisesMessage(OperacaoRecusada, services.LIMITE_DE_QUEM_E_NOVO):
            self.marcar(dias, agora=agora)

    def test_quem_e_novo_marca_duas_ate_a_primeira_acontecer(self):
        quinta = self.marcar(0)  # quinta, 10/12, das 19h às 23h
        self.marcar(1)
        self.recusa_a_terceira()
        (ana,) = self.entrar(quinta, 'ana')
        services.fazer_checkin(quinta, ana.usuario, quinta.checkin_token, agora=as_(18, 50))
        self.recusa_a_terceira(agora=as_(22, 59))  # ainda está acontecendo
        for dias in (2, 3, 4):  # acabou, com gente: não há mais limite
            self.marcar(dias, agora=as_(23))

    def test_sem_checkin_o_limite_continua_mas_a_que_passou_sai_da_conta(self):
        self.marcar(0)
        self.marcar(1)
        self.marcar(2, agora=as_(23))
        self.recusa_a_terceira(3, agora=as_(23))

    def test_a_cancelada_sai_da_conta(self):
        quinta = self.marcar(0)
        self.marcar(1)
        services.cancelar_mesa(quinta, quinta.organizador, agora=ANTES)
        self.marcar(2)

    def test_a_equipe_da_loja_nao_tem_limite(self):
        LojaMembro.objects.create(loja=self.loja, usuario=self.pessoa('bruno'))
        for dias in range(4):
            self.marcar(dias)

    def test_cria_e_publica(self):
        mesa = self.criar()
        self.assertEqual(mesa.status, Mesa.Status.ABERTA)
        self.assertTrue(Mesa.objects.filter(pk=mesa.pk).exists())

    def test_no_futuro_ate_30_dias(self):
        with self.assertRaisesMessage(OperacaoRecusada, 'A mesa precisa começar no futuro'):
            self.criar(inicio=ANTES)
        self.criar(inicio=ANTES + timedelta(days=30))
        with self.assertRaisesMessage(OperacaoRecusada, 'até 30 dias à frente'):
            self.criar(inicio=ANTES + timedelta(days=30, minutes=30))

    def test_pode_passar_da_meia_noite(self):
        mesa = self.criar(inicio=as_(21), fim=as_(21) + timedelta(hours=4))
        self.assertEqual(mesa.duracao, timedelta(hours=4))

    def test_vagas_mais_quem_organiza_cabem_na_loja(self):
        with self.assertRaises(ValidationError):
            self.criar(vagas=12)  # 12 + 1 > 12 lugares
        self.criar(vagas=11)

    def test_quem_organiza_nao_pode_estar_em_outra_mesa_no_horario(self):
        bruno = self.pessoa('bruno')
        services.entrar_na_mesa(self.criar_mesa(as_(20), as_(22), titulo='Catan'), bruno, agora=ANTES)
        with self.assertRaisesMessage(OperacaoRecusada, 'Você já está na mesa "Catan"'):
            self.criar(organizador=bruno)

    def test_loja_cheia_recusa_e_um_lugar_basta(self):
        self.criar_evento(as_(18), as_(23), lugares=11)
        mesa = self.criar(vagas=4)  # sobra 1 lugar: o de quem organiza (as vagas vão para a espera)
        self.assertEqual(services.lugares_livres(self.loja, mesa.inicio, mesa.fim), 0)
        with self.assertRaisesMessage(OperacaoRecusada, 'A loja está cheia nesse horário'):
            self.criar(organizador=self.pessoa('larissa'))


class CancelarMesaTests(ParticipacaoTestCase):
    """Cancelam quem organiza, até o início, e a equipe da loja, também depois (2026-12-25)."""

    def test_quem_organiza_ate_o_inicio(self):
        mesa = self.criar_mesa(as_(19), as_(23))
        with self.assertRaisesMessage(OperacaoRecusada, 'A mesa já começou'):
            services.cancelar_mesa(mesa, self.mestre, agora=as_(19))
        services.cancelar_mesa(mesa, self.mestre, agora=as_(18, 59))
        mesa.refresh_from_db()
        self.assertEqual((mesa.status, mesa.cancelada_pela_loja), (Mesa.Status.CANCELADA, False))
        with self.assertRaisesMessage(OperacaoRecusada, 'já foi cancelada'):
            services.cancelar_mesa(mesa, self.mestre, agora=as_(18, 59))

    def test_a_equipe_da_loja_tambem_depois_do_inicio_e_a_mesa_guarda_que_foi_a_loja(self):
        admin = get_user_model().objects.create(username='admin', is_superuser=True)
        for pessoa in (self.da_equipe('runa'), self.da_equipe('dono', papel=LojaMembro.Papel.DONO), admin):
            with self.subTest(pessoa=pessoa.username):
                mesa = self.criar_mesa(as_(19), as_(23))
                with self.assertRaisesMessage(OperacaoRecusada, 'A mesa já começou'):
                    services.cancelar_mesa(mesa, pessoa, agora=as_(23))  # já acabou
                services.cancelar_mesa(mesa, pessoa, agora=as_(19, 30))
                mesa.refresh_from_db()
                self.assertEqual((mesa.status, mesa.cancelada_pela_loja), (Mesa.Status.CANCELADA, True))

    def test_depois_do_inicio_com_checkin_nem_a_equipe_cancela(self):
        mesa = self.criar_mesa(as_(19), as_(23), confirmados=2)
        mesa.inscricoes.filter(usuario=self.jogadores[0]).update(checkin_em=as_(18, 50))
        with self.assertRaisesMessage(OperacaoRecusada, 'A mesa já começou'):
            services.cancelar_mesa(mesa, self.da_equipe('runa'), agora=as_(19, 10))

    def test_mais_ninguem_cancela(self):
        mesa = self.criar_mesa(as_(19), as_(23))
        self.entrar(mesa, 'ana')
        outra_loja = Loja.objects.create(nome='Outra', slug='outra', endereco='Rua', cidade='Joinville', lugares=10,
                                         modelo_cobranca=Loja.ModeloCobranca.CONSUMO)
        # Quem joga, quem está de fora, e a equipe de outra loja.
        for pessoa in (self.pessoa('ana'), self.pessoa('zeca'), self.da_equipe('vizinha', loja=outra_loja)):
            with self.subTest(pessoa=pessoa.username), \
                 self.assertRaisesMessage(OperacaoRecusada, 'Só quem organiza e a equipe da loja podem cancelar a mesa.'):
                services.cancelar_mesa(mesa, pessoa, agora=ANTES)
        mesa.refresh_from_db()
        self.assertEqual(mesa.status, Mesa.Status.ABERTA)

    def test_quem_e_da_equipe_e_cancela_a_propria_mesa_cancela_como_quem_organiza(self):
        runa = self.da_equipe('runa')
        mesa = self.criar_mesa(as_(19), as_(23), organizador=runa)
        services.cancelar_mesa(mesa, runa, agora=ANTES)
        mesa.refresh_from_db()
        self.assertFalse(mesa.cancelada_pela_loja)

    def test_inscricoes_ficam_e_a_espera_das_outras_mesas_sobe(self):
        self.criar_evento(as_(18), as_(23), lugares=8)
        dnd = self.criar_mesa(as_(19), as_(23), vagas=2, titulo='D&D')
        (zeca,) = self.entrar(dnd, 'zeca')                 # torneio 8 + D&D 2 = 10
        tormenta = self.criar_mesa(as_(19), as_(23), vagas=4, titulo='Tormenta')
        _, ana = self.entrar(tormenta, 'yara', 'ana')      # + Tormenta 2 = 12; Ana: loja cheia
        self.assertEqual(ana.status, Inscricao.Status.ESPERA)
        services.cancelar_mesa(dnd, self.mestre, agora=as_(12))  # libera 2 lugares
        self.assertEqual(self.status(ana), Inscricao.Status.CONFIRMADO)
        self.assertEqual(self.status(zeca), Inscricao.Status.CONFIRMADO)  # histórico: fica como estava


class ParticipacaoNaPaginaTests(ParticipacaoTestCase):
    """O botão da página segue as regras do entrar/sair: nunca oferece o que vai ser recusado."""

    def ver(self, mesa, usuario, agora=ANTES):
        mesa = Mesa.objects.com_contagens().get(pk=mesa.pk)
        estado = services.estado_da_mesa(mesa, agora=agora)
        return services.participacao_na_mesa(mesa, usuario, estado, agora=agora)

    def test_fora_da_mesa_com_vaga_entra_e_lotada_vai_para_a_espera(self):
        mesa = self.criar_mesa(as_(19), as_(23), vagas=2)
        self.assertEqual(self.ver(mesa, AnonymousUser()).acao, Acao.ENTRAR)
        self.entrar(mesa, 'ana', 'beto')
        self.assertEqual(self.ver(mesa, AnonymousUser()).acao, Acao.ESPERA)
        self.assertEqual(self.ver(mesa, self.pessoa('caio')).acao, Acao.ESPERA)

    def test_lotada_depois_da_trava_avisa_que_a_espera_fechou(self):
        mesa = self.criar_mesa(as_(19), as_(23), vagas=1)
        self.entrar(mesa, 'ana')
        self.assertEqual(self.ver(mesa, AnonymousUser(), agora=as_(18, 29)).acao, Acao.ESPERA)
        depois = self.ver(mesa, AnonymousUser(), agora=as_(18, 30))
        self.assertIsNone(depois.acao)
        self.assertEqual(depois.aviso, services.ESPERA_FECHADA)

    def test_com_vaga_depois_da_trava_ainda_entra(self):
        mesa = self.criar_mesa(as_(19), as_(23), vagas=2)
        self.assertEqual(self.ver(mesa, AnonymousUser(), agora=as_(18, 45)).acao, Acao.ENTRAR)

    def test_confirmada_sai_ate_a_trava(self):
        mesa = self.criar_mesa(as_(19), as_(23))
        self.entrar(mesa, 'ana')
        ana = self.pessoa('ana')
        # 18h29: ainda dá para sair; às 18h30 a saída fecha e o check-in abre.
        self.assertEqual(self.ver(mesa, ana, agora=as_(18, 29)),
                         services.Participacao(papel='confirmado', acao=Acao.SAIR))
        depois = self.ver(mesa, ana, agora=as_(18, 30))
        self.assertEqual((depois.acao, depois.aviso, depois.checkin_aberto), (None, services.SAIDA_FECHADA, True))

    def test_na_espera_mostra_a_posicao_e_sai_a_qualquer_momento(self):
        mesa = self.criar_mesa(as_(19), as_(23), vagas=1)
        self.entrar(mesa, 'ana', 'beto', 'caio')
        caio = self.ver(mesa, self.pessoa('caio'), agora=as_(18, 50))
        self.assertEqual((caio.papel, caio.posicao, caio.acao), ('espera', 2, Acao.SAIR_DA_ESPERA))

    def test_a_espera_fecha_na_trava_e_a_pagina_para_de_prometer_a_vaga(self):
        mesa = self.criar_mesa(as_(19), as_(23), vagas=1)
        self.entrar(mesa, 'ana', 'beto')
        beto = self.pessoa('beto')
        self.assertFalse(self.ver(mesa, beto, agora=as_(18, 29)).espera_fechada)
        for hora in (as_(18, 30), as_(20), as_(23, 30)):  # na trava, durante e depois da mesa
            self.assertTrue(self.ver(mesa, beto, agora=hora).espera_fechada)
        self.assertFalse(self.ver(mesa, self.pessoa('ana'), agora=as_(18, 30)).espera_fechada)  # tem lugar

    def test_quem_organiza_cancela_ate_o_inicio(self):
        mesa = self.criar_mesa(as_(19), as_(23))
        self.assertEqual(self.ver(mesa, self.mestre, agora=as_(18, 59)),
                         services.Participacao(papel='organizador', pode_cancelar=True, checkin_aberto=True,
                                               ve_chegadas=True))
        self.assertFalse(self.ver(mesa, self.mestre, agora=as_(19)).pode_cancelar)

    def test_a_equipe_da_loja_cancela_e_entra_na_mesa_como_qualquer_um(self):
        mesa = self.criar_mesa(as_(19), as_(23))
        runa = self.da_equipe('runa')
        self.assertEqual(self.ver(mesa, runa, agora=as_(18, 30)),
                         services.Participacao(acao=Acao.ENTRAR, pode_cancelar=True, checkin_aberto=True,
                                               pode_mostrar_qr=True, ve_chegadas=True))
        self.entrar(mesa, 'runa')
        jogando = self.ver(mesa, runa)
        self.assertEqual((jogando.papel, jogando.acao, jogando.pode_cancelar), ('confirmado', Acao.SAIR, True))
        comecou = self.ver(mesa, runa, agora=as_(19))
        self.assertEqual((comecou.pode_cancelar, comecou.pode_mostrar_qr), (True, True))
        mesa.inscricoes.update(checkin_em=as_(19))
        self.assertFalse(self.ver(mesa, runa, agora=as_(19, 1)).pode_cancelar)

    def test_depois_do_inicio_nao_ha_botao(self):
        mesa = self.criar_mesa(as_(19), as_(23))
        self.entrar(mesa, 'ana')
        self.assertEqual(self.ver(mesa, self.pessoa('ana'), agora=as_(19)),
                         services.Participacao(papel='confirmado', checkin_aberto=True, ve_chegadas=True))
        self.assertEqual(self.ver(mesa, AnonymousUser(), agora=as_(19)), services.Participacao(checkin_aberto=True))

    def test_quem_saiu_volta_a_ver_o_entrar(self):
        mesa = self.criar_mesa(as_(19), as_(23))
        self.entrar(mesa, 'ana')
        services.sair_da_mesa(mesa, self.pessoa('ana'), agora=ANTES)
        self.assertEqual(self.ver(mesa, self.pessoa('ana')), services.Participacao(acao=Acao.ENTRAR))
