"""Quem recebe um aviso automático, e o que ele diz (decisões de 2026-12-27, nota 16 do vault).

- A mesa foi cancelada: todos os que estavam nela e na fila, e quem organiza, menos quem cancelou.
- A fila andou: quem ganhou a vaga.

Os services.py chamam estas funções dentro da transação; o contas/avisos.py manda depois dela.
O "Avisar" pelo WhatsApp continua, para quem não ativou os avisos.
"""

from contas import avisos

from .formatos import dia_e_data, hora
from .models import TRAVA_SAIDA, Inscricao


def mesas_canceladas(mesas, quem_cancelou):
    inscritos = {}
    ativas = Inscricao.objects.filter(mesa__in=mesas).exclude(status=Inscricao.Status.CANCELADO)
    for mesa, pessoa in ativas.values_list('mesa_id', 'usuario_id'):
        inscritos.setdefault(mesa, set()).add(pessoa)
    avisos.enviar([
        avisos.Mensagem(
            pessoas=tuple((inscritos.get(mesa.pk, set()) | {mesa.organizador_id}) - {quem_cancelou.pk}),
            titulo='Mesa cancelada', texto=f'{_mesa(mesa)}. {_quem(mesa)}',
            url=mesa.get_absolute_url(), ate=mesa.fim,
        )
        for mesa in mesas
    ])


def ganharam_a_vaga(inscricoes):
    avisos.enviar([
        avisos.Mensagem(
            pessoas=(inscricao.usuario_id,),
            titulo='Você ganhou a vaga!',
            texto=f'{_mesa(inscricao.mesa)}. Se não puder ir, saia da mesa até {_ate_quando_sair(inscricao.mesa)}.',
            url=inscricao.mesa.get_absolute_url(), ate=inscricao.mesa.inicio,
        )
        for inscricao in inscricoes
    ])


def _mesa(mesa):
    """"Tormenta20: A torre do mago, quinta, 24/12, às 19h"."""
    dia = dia_e_data(mesa.inicio)
    return f'{mesa.titulo_com_jogo}, {dia[0].lower()}{dia[1:]}, às {hora(mesa.inicio)}'


def _quem(mesa):
    if not mesa.cancelada_pela_loja:
        return f'{mesa.organizador.nome_publico} cancelou.'
    motivo = mesa.motivo_do_cancelamento.strip().rstrip('.')
    return f'A loja cancelou: {motivo}.' if motivo else 'A loja cancelou.'


def _ate_quando_sair(mesa):
    limite = mesa.inicio - TRAVA_SAIDA
    dia = dia_e_data(limite).split(',')[0].lower()
    return f'{hora(limite)} de {dia}'
