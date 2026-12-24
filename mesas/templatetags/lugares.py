"""Os lugares da mesa em hexágonos, como peças de jogo: {% load lugares %}.

Os pequenos vão no cartão da agenda (<c-lugares>); os grandes, com o nome das
pessoas, na página da mesa (<c-assentos>) e na tela do QR (<c-chegadas>).
"""

from itertools import zip_longest
from math import ceil, sqrt

from django import template

register = template.Library()

# Acima disso os hexágonos não cabem numa linha do cartão no celular: fica só o texto.
LIMITE = 10

# Na página da mesa, até 5 peças cabem numa linha do celular; mais que isso, são duas.
NUMA_LINHA = 5


@register.filter
def lugares(mesa, estado):
    """Um hexágono por lugar de jogador, na ordem: 'ocupado' (já tem alguém),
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


@register.simple_tag
def assentos(mesa, estado, jogadores):
    """Os lugares com quem está em cada um: [('ocupado', Ana), ('livre', None), ...].

    Quando a mesa já não aceita inscrição, só quem tinha lugar. Vazio com mais
    de LIMITE lugares: a página mostra os nomes em pílulas.
    """
    if mesa.vagas > LIMITE:
        return []
    situacoes = lugares(mesa, estado) or ['ocupado'] * len(jogadores)
    return list(zip_longest(situacoes, jogadores[:len(situacoes)]))


@register.filter
def colunas(quantos):
    """Quantas peças por linha, para as duas linhas ficarem parelhas: 5 → 5, 6 → 3 e 3, 7 → 4 e 3."""
    return quantos if quantos <= NUMA_LINHA else ceil(quantos / 2)


@register.filter
def bloco(quantos):
    """Quantas peças por linha num bloco quase quadrado, ao lado do QR: 1 → 1, 4 → 2, 5 → 3, 9 → 3, 10 → 4."""
    return ceil(sqrt(quantos))


@register.filter
def em_pecas(pessoas):
    """Se as pessoas cabem em hexágonos. Com mais de LIMITE, a página mostra os nomes em pílulas."""
    return len(pessoas) <= LIMITE
