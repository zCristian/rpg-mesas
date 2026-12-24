"""Como a peça (o hexágono) de cada pessoa aparece.

As views chamam vestir() com as pessoas da página, e o <c-assentos.peca> lê
`pessoa.aparencia`. Quem não foi vestido sai com a peça padrão, roxa: esquecer
o vestir() tira a cor, mas não quebra a página nem consulta o banco sem querer.
"""

from dataclasses import dataclass

from django.conf import settings

from .catalogo import CORES, LINHA, MOLDURAS, SIMPLES, Moldura
from .models import Escolha


@dataclass(frozen=True)
class Aparencia:
    cor: str = ''  # o slug no catálogo; vazio é a peça padrão
    linha: bool = False
    simples: bool = False
    moldura: Moldura | None = None


PADRAO = Aparencia()


def montar(cor='', moldura=''):
    """A aparência de quem escolheu isto. O que saiu do catálogo volta ao padrão."""
    return Aparencia(cor=cor if cor in CORES else '', linha=moldura == LINHA, simples=moldura == SIMPLES,
                     moldura=MOLDURAS.get(moldura))


def vestir(pessoas):
    """Põe `aparencia` em cada pessoa, com uma consulta, seja qual for o número delas.

    Com a chave COSMETICOS desligada, não faz nada e não lê o banco.
    """
    pessoas = list(pessoas)
    if not settings.COSMETICOS or not pessoas:
        return
    escolhas = Escolha.objects.in_bulk({pessoa.pk for pessoa in pessoas})
    for pessoa in pessoas:
        escolha = escolhas.get(pessoa.pk)
        pessoa.aparencia = montar(escolha.cor, escolha.moldura) if escolha else PADRAO
