"""As bolinhas dos lugares da mesa, como as da ficha de personagem: {% load lugares %}."""

from django import template

register = template.Library()

# Acima disso as bolinhas não cabem numa linha do cartão no celular: fica só o texto.
LIMITE = 10


@register.filter
def lugares(mesa, estado):
    """Uma bolinha por lugar de jogador, na ordem: 'ocupado' (já tem alguém),
    'livre' (dá para entrar agora) e 'fechado' (a mesa tem o lugar, mas a loja
    está cheia nesse horário). Ex.: 4 lugares, 2 confirmados e a loja com 1
    lugar livre → ocupado, ocupado, livre, fechado.

    Vazio quando a mesa já não aceita inscrição (começou, acabou, cancelada)
    ou tem mais de LIMITE lugares. Uso: {{ mesa|lugares:estado }}.
    """
    if not estado.aceita_inscricao or mesa.vagas > LIMITE:
        return []
    ocupados = min(mesa.confirmados, mesa.vagas)
    livres = min(estado.vagas, mesa.vagas - ocupados)
    return ['ocupado'] * ocupados + ['livre'] * livres + ['fechado'] * (mesa.vagas - ocupados - livres)
