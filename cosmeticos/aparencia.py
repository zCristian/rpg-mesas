"""Como a peça (o hexágono) de cada pessoa aparece.

As views chamam vestir() com as pessoas da página, e o <c-assentos.peca> lê
`pessoa.aparencia`. Quem não foi vestido sai com a peça padrão, roxa: esquecer
o vestir() tira a cor, mas não quebra a página nem consulta o banco sem querer.
"""

from dataclasses import dataclass

from django.conf import settings

from . import catalogo
from .models import Escolha


@dataclass(frozen=True)
class Aparencia:
    cor: str = ''  # o slug no catálogo; vazio é a peça padrão


PADRAO = Aparencia()


def vestir(pessoas):
    """Põe `aparencia` em cada pessoa, com uma consulta só, seja qual for o número delas.

    Com a chave COSMETICOS desligada, não faz nada e não lê o banco.
    """
    pessoas = list(pessoas)
    if not settings.COSMETICOS or not pessoas:
        return
    escolhas = Escolha.objects.in_bulk({pessoa.pk for pessoa in pessoas})
    for pessoa in pessoas:
        pessoa.aparencia = _montar(escolhas.get(pessoa.pk))


def _montar(escolha):
    if escolha is None:
        return PADRAO
    # Uma cor que saiu do catálogo não tem mais desenho: a pessoa volta ao padrão.
    return Aparencia(cor=escolha.cor if escolha.cor in catalogo.CORES else '')
