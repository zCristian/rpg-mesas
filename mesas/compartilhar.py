"""Textos para compartilhar no WhatsApp e para a prévia do link (Open Graph).

Decisões de 2026-12-22 (nota 05 do vault): o texto da mesa segue o exemplo
aprovado, e a prévia mostra dia, horário, loja, vagas e custo.
"""

from urllib.parse import quote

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


def link_whatsapp(texto):
    """Link que abre o WhatsApp (app ou web) com o texto pronto para enviar."""
    return 'https://wa.me/?text=' + quote(texto, safe='')


def texto_da_mesa(mesa, estado, url):
    """Ex.:
        Bora jogar? *Tormenta20: one-shot para iniciantes*
        Quinta, 24/12, das 19h às 23h, na Dalaran Games
        2 vagas · ~R$ 16 por pessoa
        https://.../m/12/

    O *asterisco* é negrito no WhatsApp; o link no fim gera a prévia.
    """
    linhas = [
        f'Bora jogar? *{mesa.titulo}*',
        f'{dia_e_data(mesa.inicio)}, das {hora(mesa.inicio)} às {hora(mesa.fim)}, na {mesa.loja.nome}',
    ]
    if estado.situacao == Situacao.VAGAS:
        linhas.append(f'{vagas(estado.vagas)} · {custo_resumido(mesa)}')
    elif estado.situacao in _SITUACAO_NO_WHATSAPP:
        linhas.append(f'{_SITUACAO_NO_WHATSAPP[estado.situacao]} · {custo_resumido(mesa)}')
    linhas.append(url)
    return '\n'.join(linhas)


def texto_da_loja(loja, url):
    return f'Agenda de mesas da {loja.nome}: {url}'


def previa_da_mesa(mesa, estado):
    """Descrição da prévia: "Qui 24/12 · 19h–23h · Dalaran Games · 2 vagas · ~R$ 16 por pessoa"."""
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
