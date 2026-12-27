"""Avisos automáticos: quem recebe, o que diz, e o envio pelo Web Push (contas/avisos.py e mesas/avisos.py)."""

import json
import os
from contextlib import contextmanager
from datetime import timedelta
from unittest import mock

import http_ece
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from django.core.exceptions import ValidationError
from django.urls import reverse
from pywebpush import WebPushException

from contas import avisos
from contas.models import Aparelho
from mesas import services
from mesas.models import Inscricao, LojaMembro

from .base import ANTES, LojaTestCase, as_

FCM = 'https://fcm.googleapis.com/fcm/send/'


def navegador():
    """O que um navegador cria ao ativar os avisos: a chave dele (fica lá) e as que o site recebe."""
    chave, segredo = ec.generate_private_key(ec.SECP256R1()), os.urandom(16)
    ponto = chave.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    em_texto = lambda dados: avisos.base64.urlsafe_b64encode(dados).rstrip(b'=').decode()
    return chave, segredo, {'p256dh': em_texto(ponto), 'auth': em_texto(segredo)}


class NaHora:
    """No lugar da Thread: manda na hora, para o teste ver."""

    def __init__(self, target, args):
        self.start = lambda: target(*args)


class AvisosTestCase(LojaTestCase):
    def setUp(self):
        for pessoa in (self.mestre, *self.jogadores[:4]):
            self.ativar(pessoa)

    def ativar(self, pessoa, nome=''):
        return avisos.registrar(pessoa, FCM + (nome or pessoa.username), **navegador()[2])

    @contextmanager
    def enviados(self, **webpush):
        """O que foi mandado: [(quem, título, texto, url)]."""
        saiu = []

        def anotar(registro, dados, **resto):
            quem = Aparelho.objects.get(endereco=registro['endpoint']).usuario.username
            saiu.append((quem, *json.loads(dados).values()))

        with (mock.patch.object(avisos, 'Thread', NaHora), mock.patch.object(avisos, 'connection'),
              mock.patch.object(avisos, 'ThreadPoolExecutor') as fila,
              mock.patch.object(avisos, 'webpush', **(webpush or {'side_effect': anotar})),
              self.captureOnCommitCallbacks(execute=True)):
            fila.return_value.__enter__.return_value.map = map  # uma entrega por vez, na conexão do teste
            yield saiu


class QuemRecebeTests(AvisosTestCase):
    def test_quem_organiza_cancela_e_todos_os_outros_sabem(self):
        mesa = self.criar_mesa(as_(19), as_(22), confirmados=2, espera=1, titulo='A torre')
        with self.enviados() as saiu:
            services.cancelar_mesa(mesa, self.mestre, agora=ANTES)
        self.assertEqual({quem for quem, *_ in saiu}, {'jogador0', 'jogador1', 'jogador2'})
        self.assertEqual(saiu[0][1:], (
            'Mesa cancelada', 'Tormenta20: A torre, quinta, 10/12, às 19h. mestre cancelou.', mesa.get_absolute_url(),
        ))

    def test_quem_ja_tinha_saido_nao_recebe(self):
        mesa = self.criar_mesa(as_(19), as_(22), confirmados=2)
        services.sair_da_mesa(mesa, self.jogadores[0], agora=ANTES)
        with self.enviados() as saiu:
            services.cancelar_mesa(mesa, self.mestre, agora=ANTES)
        self.assertEqual([quem for quem, *_ in saiu], ['jogador1'])

    def test_a_loja_cancela_varias_com_motivo_e_quem_organiza_tambem_sabe(self):
        equipe = self.jogadores[11]
        LojaMembro.objects.create(loja=self.loja, usuario=equipe)
        self.ativar(equipe)
        mesas = [self.criar_mesa(as_(14), as_(16), confirmados=1), self.criar_mesa(as_(19), as_(22))]
        with self.enviados() as saiu:
            services.cancelar_mesas(self.loja, [m.pk for m in mesas], equipe, motivo='Falta de luz.', agora=ANTES)
        self.assertEqual(sorted(quem for quem, *_ in saiu), ['jogador0', 'mestre', 'mestre'])
        self.assertTrue(all(texto.endswith('A loja cancelou: Falta de luz.') for _, _, texto, _ in saiu))

    def test_quem_sobe_da_fila_recebe_e_so_ele(self):
        mesa = self.criar_mesa(as_(19), as_(22), confirmados=1, espera=2, vagas=1, titulo='A torre')
        with self.enviados() as saiu:
            services.sair_da_mesa(mesa, self.jogadores[0], agora=ANTES)
        self.assertEqual(saiu, [(
            'jogador1', 'Você ganhou a vaga!',
            'Tormenta20: A torre, quinta, 10/12, às 19h. Se não puder ir, saia da mesa até 18h30 de quinta.',
            mesa.get_absolute_url(),
        )])

    def test_operacao_recusada_nao_avisa(self):
        mesa = self.criar_mesa(as_(19), as_(22), confirmados=1)
        with self.enviados() as saiu, self.assertRaises(services.OperacaoRecusada):
            services.cancelar_mesa(mesa, self.jogadores[0], agora=ANTES)
        self.assertEqual(saiu, [])


class EnvioTests(AvisosTestCase):
    def cancelar(self, **webpush):
        mesa = self.criar_mesa(as_(19), as_(22), confirmados=1)
        with self.enviados(**webpush):
            services.cancelar_mesa(mesa, self.mestre, agora=ANTES)
        mesa.refresh_from_db()
        return mesa

    def test_vai_a_todos_os_aparelhos_da_pessoa(self):
        self.ativar(self.jogadores[0], 'notebook')
        mesa = self.criar_mesa(as_(19), as_(22), confirmados=1)
        with self.enviados() as saiu:
            services.cancelar_mesa(mesa, self.mestre, agora=ANTES)
        self.assertEqual([quem for quem, *_ in saiu], ['jogador0', 'jogador0'])

    def test_aparelho_que_nao_existe_mais_e_esquecido(self):
        for situacao, sobra in ((410, False), (404, False), (500, True)):
            with self.subTest(situacao):
                self.ativar(self.jogadores[0])
                with self.assertLogs('contas.avisos') if sobra else self.assertNoLogs('contas.avisos'):
                    self.cancelar(side_effect=WebPushException('não', response=mock.Mock(status_code=situacao)))
                self.assertEqual(self.jogadores[0].aparelhos.exists(), sobra)
                Inscricao.objects.all().delete()

    def test_se_o_envio_falhar_a_mesa_continua_cancelada(self):
        with self.assertLogs('contas.avisos', 'ERROR'):
            mesa = self.cancelar(side_effect=OSError('sem rede'))
        self.assertEqual(mesa.status, mesa.Status.CANCELADA)

    def test_o_aparelho_consegue_ler_e_o_servico_so_ve_o_site(self):
        chave, segredo, chaves = navegador()
        aparelho = avisos.registrar(self.jogadores[0], FCM + 'real', **chaves)
        mensagem = avisos.Mensagem((), 'Mesa cancelada', 'Às 19h', '/m/1/', avisos.timezone.now() + timedelta(hours=2))
        with mock.patch('requests.post', return_value=mock.Mock(status_code=201)) as post:
            self.assertTrue(avisos._entregar(aparelho, mensagem))
        corpo, cabecalhos = post.call_args.kwargs['data'], post.call_args.kwargs['headers']
        self.assertEqual(json.loads(http_ece.decrypt(corpo, private_key=chave, auth_secret=segredo)),
                         {'titulo': 'Mesa cancelada', 'texto': 'Às 19h', 'url': '/m/1/'})
        self.assertAlmostEqual(int(cabecalhos['ttl']), 7200, delta=5)
        assinatura = cabecalhos['Authorization'].split('t=')[1].split('.')[1]
        quem_manda = json.loads(avisos._decodificar(assinatura))['sub']
        self.assertTrue(quem_manda.startswith('https://'))  # nunca o e-mail de alguém
        self.assertIn(avisos.chave_publica(), cabecalhos['Authorization'])


class AparelhoTests(LojaTestCase):
    def setUp(self):
        self.ana, self.beto = self.jogadores[:2]
        self.chaves = navegador()[2]
        self.registro = {'endpoint': FCM + 'ana', 'expirationTime': None, 'keys': self.chaves}

    def mandar(self, nome='ativar_avisos', dados=None):
        return self.client.post(reverse(f'contas:{nome}'), dados or self.registro, content_type='application/json')

    def test_ativar_duas_vezes_e_um_aparelho_so(self):
        self.client.force_login(self.ana)
        self.assertEqual([self.mandar().status_code, self.mandar().status_code], [204, 204])
        self.assertEqual(Aparelho.objects.get().usuario, self.ana)

    def test_desativar_so_mexe_no_proprio_aparelho(self):
        avisos.registrar(self.beto, FCM + 'beto', **self.chaves)
        self.client.force_login(self.ana)
        self.mandar()
        self.mandar('desativar_avisos', {'endpoint': FCM + 'beto'})
        self.assertEqual(Aparelho.objects.count(), 2)
        self.mandar('desativar_avisos', {'endpoint': FCM + 'ana'})
        self.assertEqual(Aparelho.objects.get().usuario, self.beto)

    def test_sair_da_conta_esquece_este_aparelho_e_mantem_os_outros(self):
        avisos.registrar(self.ana, FCM + 'notebook', **self.chaves)
        self.client.force_login(self.ana)
        self.mandar()
        self.client.post(reverse('account_logout'))
        self.assertEqual(Aparelho.objects.get().endereco, FCM + 'notebook')

    def test_outra_pessoa_entra_no_mesmo_aparelho_e_ele_passa_a_ser_dela(self):
        for pessoa in (self.ana, self.beto):
            self.client.force_login(pessoa)
            self.mandar()
        self.assertEqual(Aparelho.objects.get().usuario, self.beto)

    def test_guarda_os_10_aparelhos_mais_recentes(self):
        for n in range(12):
            avisos.registrar(self.ana, f'{FCM}{n}', **self.chaves)
        self.assertEqual(self.ana.aparelhos.count(), 10)
        self.assertFalse(self.ana.aparelhos.filter(endereco=FCM + '0').exists())

    def test_sem_login_nao_registra(self):
        self.assertEqual(self.mandar().status_code, 403)
        self.assertEqual(self.mandar('desativar_avisos').status_code, 403)

    def test_o_servidor_so_chama_os_servicos_de_notificacao(self):
        for bom in ('https://updates.push.services.mozilla.com/wpush/v2/x', 'https://web.push.apple.com/x',
                    'https://wns2-bl2p.notify.windows.com/w/?token=x'):
            with self.subTest(bom):
                avisos.registrar(self.ana, bom, **self.chaves)
        for ruim in ('http://fcm.googleapis.com/x', 'https://localhost/x', 'https://169.254.169.254/x', 'https://[::1',
                     'https://fcm.googleapis.com.exemplo.com/x', 'https://exemplofcm.googleapis.com/x',
                     'https://fcm.googleapis.com:8080/x', 'https://fcm.googleapis.com@exemplo.com/x', ''):
            with self.subTest(ruim), self.assertRaises(ValidationError):
                avisos.registrar(self.ana, ruim, **self.chaves)

    def test_registro_torto_e_recusado(self):
        self.client.force_login(self.ana)
        for dados in ({'endpoint': FCM}, [1], {**self.registro, 'keys': {'p256dh': 'x', 'auth': 'y'}},
                      {**self.registro, 'keys': None}, {**self.registro, 'endpoint': 5}):
            with self.subTest(dados):
                self.assertEqual(self.mandar(dados=dados).status_code, 400)


class TelaTests(LojaTestCase):
    PERGUNTA = 'data-avisos="mesa" hidden'

    def test_a_pergunta_so_aparece_para_quem_esta_na_mesa(self):
        inicio = avisos.timezone.now() + timedelta(days=2)
        mesa = self.criar_mesa(inicio, inicio + timedelta(hours=3), confirmados=1, espera=1)
        for pessoa, texto in ((self.mestre, 'Se a loja cancelar a mesa.'), (self.jogadores[0], 'Se a mesa for cancelada.'),
                              (self.jogadores[1], 'Se você ganhar a vaga ou se a mesa for cancelada.'), (self.jogadores[5], None)):
            with self.subTest(pessoa.username):
                self.client.force_login(pessoa)
                resposta = self.client.get(mesa.get_absolute_url())
                if texto:
                    self.assertContains(resposta, self.PERGUNTA)
                    self.assertContains(resposta, texto)
                else:
                    self.assertNotContains(resposta, self.PERGUNTA)

    def test_o_perfil_liga_e_desliga(self):
        self.client.force_login(self.mestre)
        resposta = self.client.get(reverse('contas:perfil'))
        self.assertContains(resposta, 'data-avisos="perfil" hidden')
        self.assertContains(resposta, avisos.chave_publica())
        self.assertContains(resposta, 'js/avisos.js')

    def test_sem_login_a_pagina_nao_carrega_os_avisos(self):
        self.assertNotContains(self.client.get(reverse('mesas:home')), 'avisos.js')

    def test_o_service_worker_mostra_o_aviso(self):
        self.assertContains(self.client.get('/sw.js'), 'showNotification')
