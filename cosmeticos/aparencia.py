"""Como a peça (o hexágono) de cada pessoa aparece.

As views chamam vestir() com as pessoas da página, e o <c-assentos.peca> lê
`pessoa.aparencia`. Quem não foi vestido sai com a peça padrão, roxa: esquecer
o vestir() tira a cor, mas não quebra a página nem consulta o banco sem querer.
"""

from dataclasses import dataclass

from django.conf import settings

from .catalogo import CORES, LINHA, MOLDURAS, PADROES, SIMPLES, TEMAS, Moldura, Padrao, Tema
from .models import Escolha


@dataclass(frozen=True)
class Aparencia:
    cor: str = ''  # o slug no catálogo; vazio é a peça padrão
    padrao: Padrao | None = None  # o simples, no segundo tom da cor
    tema: Tema | None = None  # o temático, com as cores dele
    linha: bool = False
    simples: bool = False
    moldura: Moldura | None = None

    @property
    def enfeitada(self):
        """Tem algo além da cor lisa."""
        return bool(self.padrao or self.tema or self.linha or self.simples or self.moldura)


PADRAO = Aparencia()


def montar(cor='', padrao='', moldura=''):
    """A aparência de quem escolheu isto. O que saiu do catálogo volta ao padrão.

    Ou a cor, com um padrão simples ou lisa, ou um temático, que tem as próprias cores.
    """
    tema = TEMAS.get(padrao)
    return Aparencia(cor=cor if cor in CORES and not tema else '', padrao=PADROES.get(padrao), tema=tema,
                     linha=moldura == LINHA and not tema, simples=moldura == SIMPLES, moldura=MOLDURAS.get(moldura))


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
        pessoa.aparencia = montar(escolha.cor, escolha.padrao, escolha.moldura) if escolha else PADRAO
