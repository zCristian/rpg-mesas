"""Textos para compartilhar no WhatsApp.

Decisão de 2026-12-22 (nota 05 do vault): o texto da mesa segue o exemplo aprovado.
"""

from urllib.parse import quote

from .formatos import custo_resumido, dia_e_data, hora, vagas
from .services import Situacao

# O que a situação diz no texto. Mesa em andamento, encerrada ou cancelada
# não tem botão de compartilhar.
_SITUACAO_NO_WHATSAPP = {
    Situacao.LOTADA: 'Mesa lotada · entre na lista de espera',
    Situacao.LOJA_CHEIA: 'Loja cheia nesse horário · entre na lista de espera',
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

