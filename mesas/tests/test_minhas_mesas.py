"""Testes de services.mesas_da_pessoa (página "Minhas mesas", M3).

"Agora" é quinta, 10/12, às 12h. Ontem (9/12) já passou; hoje às 19h e
amanhã ainda vêm.
"""

from datetime import timedelta

from django.db import connection
from django.test.utils import CaptureQueriesContext

from mesas import services
from mesas.models import Inscricao, Mesa
from mesas.services import MinhaMesa

from .base import LojaTestCase, as_

AGORA = as_(12)
ONTEM = timedelta(days=-1)
AMANHA = timedelta(days=1)


class MesasDaPessoaTests(LojaTestCase):
    def setUp(self):
        self.ana = self.jogadores[0]

    def mesa(self, titulo, deslocamento=timedelta(0), **extra):
        return self.criar_mesa(as_(19) + deslocamento, as_(23) + deslocamento, titulo=titulo, **extra)

    def inscrever(self, mesa, status, pessoa=None, minutos=0):
        return Inscricao.objects.create(mesa=mesa, usuario=pessoa or self.ana, status=status,
                                        entrou_em=AGORA - timedelta(days=5) + timedelta(minutes=minutos))

    def proximas_e_passadas(self, pessoa=None):
        proximas, _, passadas = services.mesas_da_pessoa(pessoa or self.ana, agora=AGORA)
        return [(i.mesa.titulo, i.papel, i.posicao) for i in proximas], [(i.mesa.titulo, i.papel) for i in passadas]

    def test_proximas_em_ordem_com_o_lugar_da_pessoa(self):
        amanha = self.mesa('D&D amanhã', AMANHA, vagas=1)
        hoje = self.mesa('Tormenta hoje')
        self.inscrever(amanha, Inscricao.Status.CONFIRMADO, pessoa=self.jogadores[1], minutos=1)
        self.inscrever(amanha, Inscricao.Status.ESPERA, pessoa=self.jogadores[2], minutos=2)
        self.inscrever(amanha, Inscricao.Status.ESPERA, minutos=3)  # Ana chegou depois: 2ª da fila
        self.inscrever(hoje, Inscricao.Status.CONFIRMADO)
        proximas, passadas = self.proximas_e_passadas()
        self.assertEqual(proximas, [('Tormenta hoje', 'confirmado', None), ('D&D amanhã', 'espera', 2)])
        self.assertEqual(passadas, [])

    def test_quem_organiza_ve_as_suas(self):
        self.mesa('Tormenta hoje')
        self.assertEqual(self.proximas_e_passadas(self.mestre)[0], [('Tormenta hoje', 'organizador', None)])

    def canceladas(self, pessoa, agora=AGORA):
        proximas, canceladas, _ = services.mesas_da_pessoa(pessoa, agora=agora)
        self.assertEqual(proximas, [])
        return [(i.mesa.titulo, i.papel) for i in canceladas]

    def test_cancelada_vai_para_a_lista_dela_ate_passar_o_horario(self):
        mesa = self.mesa('Tormenta', vagas=1)
        fila = self.jogadores[1]
        self.inscrever(mesa, Inscricao.Status.CONFIRMADO)
        self.inscrever(mesa, Inscricao.Status.ESPERA, pessoa=fila)
        services.cancelar_mesa(mesa, self.mestre, agora=AGORA)
        self.assertEqual(self.canceladas(self.ana), [('Tormenta', 'confirmado')])
        self.assertEqual(self.canceladas(fila), [('Tormenta', 'espera')])
        self.assertEqual(self.canceladas(self.mestre), [])  # foi quem cancelou: já sabe
        self.assertEqual(self.canceladas(self.ana, as_(22, 59)), [('Tormenta', 'confirmado')])
        self.assertEqual(self.canceladas(self.ana, as_(23)), [])

    def test_cancelada_pela_loja_aparece_para_quem_organiza(self):
        self.mesa('Tormenta', status=Mesa.Status.CANCELADA, cancelada_pela_loja=True)
        self.assertEqual(self.canceladas(self.mestre), [('Tormenta', 'organizador')])

    def test_o_preco_nao_traz_uma_consulta_por_mesa(self):
        def consultas():
            with CaptureQueriesContext(connection) as feitas:
                proximas, _, _ = services.mesas_da_pessoa(self.ana, agora=AGORA)
                [item.custo for item in proximas]
            return len(proximas), len(feitas)
        self.inscrever(self.mesa('Joga'), Inscricao.Status.CONFIRMADO)
        self.mesa('Organiza', AMANHA, organizador=self.ana)
        antes = consultas()
        for dias in range(2, 6):
            self.inscrever(self.mesa(f'Joga em {dias} dias', AMANHA * dias), Inscricao.Status.CONFIRMADO)
            self.mesa(f'Organiza em {dias} dias', AMANHA * (dias + 5), organizador=self.ana)
        depois = consultas()
        self.assertEqual((antes[0], depois[0]), (2, 10))
        self.assertEqual(antes[1], depois[1])

    def test_quem_saiu_nao_ve_a_mesa(self):
        self.inscrever(self.mesa('Saí'), Inscricao.Status.CANCELADO)
        self.assertEqual(self.proximas_e_passadas(), ([], []))

    def test_passadas_so_onde_jogou_ou_organizou(self):
        jogou = self.mesa('Jogou ontem', ONTEM)
        esperou = self.mesa('Só esperou', ONTEM * 2)
        cancelada = self.mesa('Cancelada ontem', ONTEM * 3, status=Mesa.Status.CANCELADA)
        self.inscrever(jogou, Inscricao.Status.CONFIRMADO)
        self.inscrever(esperou, Inscricao.Status.ESPERA)
        self.inscrever(cancelada, Inscricao.Status.CONFIRMADO)
        self.assertEqual(self.proximas_e_passadas(), ([], [('Jogou ontem', 'confirmado')]))
        self.assertEqual(self.proximas_e_passadas(self.mestre)[1],
                         [('Jogou ontem', 'organizador'), ('Só esperou', 'organizador')])

    def test_mesa_acontecendo_ainda_e_proxima(self):
        mesa = self.mesa('Agora')
        self.inscrever(mesa, Inscricao.Status.CONFIRMADO)
        proximas, _, passadas = services.mesas_da_pessoa(self.ana, agora=as_(22, 59))
        self.assertEqual(([i.mesa for i in proximas], passadas), ([mesa], []))
        proximas, _, passadas = services.mesas_da_pessoa(self.ana, agora=as_(23))
        self.assertEqual((proximas, [i.mesa for i in passadas]), ([], [mesa]))

    def test_passadas_mais_recentes_primeiro_e_com_limite(self):
        for dias in range(1, 4):
            self.inscrever(self.mesa(f'{dias} dias atrás', ONTEM * dias), Inscricao.Status.CONFIRMADO)
        _, _, passadas = services.mesas_da_pessoa(self.ana, agora=AGORA, passadas_max=2)
        self.assertEqual([i.mesa.titulo for i in passadas], ['1 dias atrás', '2 dias atrás'])
