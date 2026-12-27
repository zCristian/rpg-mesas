"""Textos para compartilhar no WhatsApp e para a prévia do link (Open Graph).

Decisões de 2026-12-22 (nota 05 do vault): o texto da mesa segue o exemplo
aprovado, e a prévia mostra dia, horário, loja, vagas e custo.
"""

from datetime import UTC
from urllib.parse import quote, urlencode

from .formatos import custo_resumido, dia_curto, dia_e_data, hora, horario, vagas
from .services import Situacao

# O que a situação diz, no texto do WhatsApp e na prévia.
# Mesa em andamento, encerrada ou cancelada não tem botão de compartilhar,
# mas o link pode já ter circulado: a prévia avisa.
_SITUACAO_NO_WHATSAPP = {
    Situacao.LOTADA: 'Mesa lotada · entre na lista de espera',
    Situacao.LOJA_CHEIA: 'Loja cheia nesse horário · entre na lista de espera',
}
_SITUACAO_NA_PREVIA = {
    Situacao.LOTADA: 'Lotada',
    Situacao.LOJA_CHEIA: 'Loja cheia nesse horário',
    Situacao.ANDAMENTO: 'Acontecendo agora',
    Situacao.ENCERRADA: 'Já aconteceu',
    Situacao.CANCELADA: 'Cancelada',
}


def link_whatsapp(texto, celular=''):
    """Link que abre o WhatsApp (app ou web) com o texto pronto: numa conversa, ou para escolher com quem."""
    return f'https://wa.me/{celular}?text=' + quote(texto, safe='')


def texto_da_mesa(mesa, estado, url):
    """Ex.:
        Bora jogar? *Tormenta20: A torre do mago*
        Quinta, 24/12, das 19h às 23h, na Dalaran Games
        2 vagas · R$ 16 por pessoa
        https://.../m/12/

    O *asterisco* é negrito no WhatsApp; o link no fim gera a prévia.
    """
    linhas = [
        f'Bora jogar? *{mesa.titulo_com_jogo}*',
        f'{dia_e_data(mesa.inicio)}, das {hora(mesa.inicio)} às {hora(mesa.fim)}, na {mesa.loja.nome}',
    ]
    if estado.situacao == Situacao.VAGAS:
        linhas.append(f'{vagas(estado.vagas)} · {custo_resumido(mesa)}')
    elif estado.situacao in _SITUACAO_NO_WHATSAPP:
        linhas.append(f'{_SITUACAO_NO_WHATSAPP[estado.situacao]} · {custo_resumido(mesa)}')
    linhas.append(url)
    return '\n'.join(linhas)


def link_da_agenda(mesa, url):
    """Abre o Google Agenda com a mesa preenchida: a pessoa só confere e salva.

    Sem pedir acesso à agenda no login. Em troca, o site não consegue mudar o
    evento depois: por isso ele leva o link da mesa, para conferir antes de sair.
    """
    inicio, fim = (f'{momento.astimezone(UTC):%Y%m%dT%H%M%SZ}' for momento in (mesa.inicio, mesa.fim))
    return 'https://calendar.google.com/calendar/render?' + urlencode({
        'action': 'TEMPLATE',
        'text': mesa.titulo_com_jogo,
        'dates': f'{inicio}/{fim}',
        'location': f'{mesa.loja.nome}, {mesa.loja.endereco}, {mesa.loja.cidade}',
        'details': f'Antes de sair, confira se a mesa continua marcada: {url}',
    })


def texto_do_cancelamento(mesa, pessoa, url_da_loja):
    """O aviso da loja para uma pessoa que ia jogar.

        Oi, Bruno! Aqui é da Dalaran Games. A mesa *Tormenta20: A torre do mago*,
        de quarta, 30/12, às 19h, foi cancelada: Falta de luz.
        Outras mesas: https://.../l/dalaran/
    """
    return (
        f'Oi, {_primeiro_nome(pessoa)}! Aqui é da {mesa.loja.nome}. A mesa *{mesa.titulo_com_jogo}*, de '
        f'{dia_e_data(mesa.inicio).lower()}, às {hora(mesa.inicio)}, foi cancelada{_motivo(mesa)}.\n'
        f'Outras mesas: {url_da_loja}'
    )


def texto_para_quem_organiza(mesa, url):
    """O começo da conversa da loja com quem organiza: a equipe completa com o assunto."""
    return (
        f'Oi, {_primeiro_nome(mesa.organizador)}! Aqui é da {mesa.loja.nome}, sobre a sua mesa *{mesa.titulo_com_jogo}*, de '
        f'{dia_e_data(mesa.inicio).lower()}, às {hora(mesa.inicio)}.\n{url}\n'
    )


def _primeiro_nome(pessoa):
    return (pessoa.first_name.split() or [pessoa.nome_publico])[0]


def texto_das_canceladas(mesas, url_da_loja):
    """O mesmo aviso para um grupo, com todas as mesas: alcança quem não deixou o celular."""
    linhas = ['Mesa cancelada:' if len(mesas) == 1 else 'Mesas canceladas:']
    linhas += [f'• {dia_curto(m.inicio)}, {hora(m.inicio)}, *{m.titulo_com_jogo}*{_motivo(m)}' for m in mesas]
    return '\n'.join([*linhas, f'Outras mesas: {url_da_loja}'])


def _motivo(mesa):
    return f': {mesa.motivo_do_cancelamento}' if mesa.motivo_do_cancelamento else ''


def texto_da_loja(loja, url):
    return f'Agenda de mesas da {loja.nome}: {url}'


def previa_da_mesa(mesa, estado):
    """Descrição da prévia: "Qui 24/12 · 19h–23h · Dalaran Games · 2 vagas · R$ 16 por pessoa"."""
    if estado.situacao == Situacao.VAGAS:
        situacao = vagas(estado.vagas)
    else:
        situacao = _SITUACAO_NA_PREVIA[estado.situacao]
    partes = [dia_curto(mesa.inicio), horario(mesa.inicio, mesa.fim), mesa.loja.nome, situacao]
    if estado.aceita_inscricao:
        partes.append(custo_resumido(mesa))
    return ' · '.join(partes)


def previa_da_loja(loja, n_mesas):
    """Descrição da prévia da agenda: quantas mesas há e onde."""
    if not n_mesas:
        return f'Agenda de mesas de RPG e jogos de tabuleiro em {loja.cidade}.'
    quantas = '1 mesa' if n_mesas == 1 else f'{n_mesas} mesas'
    return (
        f'{quantas} de RPG e tabuleiro nos próximos dias em {loja.cidade}. '
        'Veja as vagas e o custo por pessoa.'
    )
