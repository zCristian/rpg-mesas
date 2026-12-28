"""Quem recebe um aviso automático, e o que ele diz (decisões de 2026-12-27, nota 16 do vault).

- A mesa foi cancelada: todos os que estavam nela e na fila, e quem organiza, menos quem cancelou.
- A fila andou: quem ganhou a vaga.
- 3h antes: quem tem lugar e quem organiza.
- O check-in abriu: a equipe da loja, que mostra o QR.

Os services.py chamam as duas primeiras dentro da transação; o contas/avisos.py manda depois dela.
O "Avisar" pelo WhatsApp continua, para quem não ativou os avisos.
"""

from datetime import timedelta

from django.db import transaction
from django.db.models import Exists, F, OuterRef
from django.urls import reverse
from django.utils import timezone

from contas import avisos

from .formatos import dia_e_data, hora
from .models import JANELA_CHECKIN, TRAVA_SAIDA, Inscricao, Mesa

LEMBRETE = timedelta(hours=3)
ATRASO_DO_CHECKIN = timedelta(minutes=10)  # se o servidor reiniciar bem na hora, ainda avisa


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


# --- Pelo relógio: o comando `relogio` chama a cada minuto ---
#
# A mesa guarda que já avisou. A linha fica travada até gravar: durante uma publicação,
# dois relógios rodam juntos por um instante, e o segundo encontra tudo feito.

@transaction.atomic
def lembrar(agora=None):
    """3h antes da mesa, a quem tem lugar e a quem organiza.

    Até a trava: depois dela, ninguém mais consegue sair. A mesa criada com menos de
    3h de antecedência não tem lembrete, porque quem está nela acabou de entrar.
    """
    agora = agora or timezone.now()
    mesas = list(
        Mesa.objects.abertas().select_for_update(of=('self',)).select_related('loja', 'jogo')
        .filter(lembrete_em=None, inicio__lte=agora + LEMBRETE, inicio__gt=agora + TRAVA_SAIDA,
                criado_em__lte=F('inicio') - LEMBRETE)
    )
    mensagens = []
    for mesa in mesas:
        comum = {'titulo': f'Sua mesa é às {hora(mesa.inicio)}', 'url': mesa.get_absolute_url(), 'ate': mesa.inicio}
        onde = f'{mesa.titulo_com_jogo}, na {mesa.loja.nome}.'
        jogadores = mesa.inscricoes.filter(status=Inscricao.Status.CONFIRMADO).values_list('usuario_id', flat=True)
        limite = hora(mesa.inicio - TRAVA_SAIDA)
        mensagens += [
            avisos.Mensagem(tuple(jogadores), texto=f'{onde} Não vai? Saia até {limite} para liberar o lugar.', **comum),
            avisos.Mensagem((mesa.organizador_id,), texto=f'{onde} Não vai? Cancele a mesa, para ninguém ir à toa.', **comum),
        ]
    Mesa.objects.filter(pk__in=[mesa.pk for mesa in mesas]).update(lembrete_em=agora)
    avisos.enviar(mensagens)
    return mesas


@transaction.atomic
def chamar_para_o_checkin(agora=None):
    """Quando o check-in abre, à equipe da loja: um aviso só para as mesas do mesmo horário.

    A mesa só com quem organiza espera: o aviso sai quando a primeira pessoa entrar, o
    que também vale para a mesa criada com o check-in já aberto.
    """
    agora = agora or timezone.now()
    confirmada = Inscricao.objects.filter(mesa=OuterRef('pk'), status=Inscricao.Status.CONFIRMADO)
    mesas = list(
        Mesa.objects.abertas().select_for_update(of=('self',)).select_related('loja', 'jogo')
        .filter(Exists(confirmada), checkin_avisado_em=None,
                inicio__lte=agora + JANELA_CHECKIN, inicio__gt=agora - ATRASO_DO_CHECKIN)
        .order_by('inicio', 'pk')
    )
    grupos = {}
    for mesa in mesas:
        grupos.setdefault((mesa.loja, mesa.inicio), []).append(mesa)
    mensagens = []
    for (loja, inicio), juntas in grupos.items():
        so_uma = len(juntas) == 1
        mensagens.append(avisos.Mensagem(
            pessoas=tuple(loja.membros.values_list('usuario_id', flat=True)),
            titulo='Check-in aberto' if so_uma else f'Check-in aberto para {len(juntas)} mesas',
            texto=f'Às {hora(inicio)}: {_em_lista([_com_pessoas(mesa) for mesa in juntas])}.',
            url=reverse('mesas:qr_da_mesa', args=[juntas[0].pk]) if so_uma else reverse('mesas:painel', args=[loja.slug]),
            ate=min(mesa.fim for mesa in juntas),
        ))
    Mesa.objects.filter(pk__in=[mesa.pk for mesa in mesas]).update(checkin_avisado_em=agora)
    avisos.enviar(mensagens)
    return mesas


def _com_pessoas(mesa):
    return f'{mesa.titulo_com_jogo} ({mesa.confirmados + 1} pessoas)'  # com quem organiza


def _em_lista(itens):
    """"A", "A e B", "A, B e C"; de 4 em diante, "A, B e mais 2": a notificação é curta."""
    if len(itens) > 3:
        itens = [*itens[:2], f'mais {len(itens) - 2}']
    return ' e '.join(filter(None, [', '.join(itens[:-1]), itens[-1]]))
