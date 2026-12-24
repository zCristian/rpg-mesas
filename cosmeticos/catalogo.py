"""O que existe para escolher. Fica no código, e não no banco: uma novidade é um
item aqui e o desenho dela no CSS, sem migração.

O banco guarda só o `slug` escolhido. Por isso um slug publicado não muda de nome.
Se um item sair daqui, quem o usava volta ao padrão do site (ver aparencia.py).
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Cor:
    slug: str  # também é a classe do CSS: .peca-cor-<slug> (static/css/componentes/aparencia.css)
    nome: str


# As 8 cores do canvas, página "Cosméticos". O roxo é o de quem não escolheu.
CORES = {cor.slug: cor for cor in [
    Cor('roxo', 'Roxo'),
    Cor('cobalto', 'Cobalto'),
    Cor('abissal', 'Abissal'),
    Cor('musgo', 'Musgo'),
    Cor('cobre', 'Cobre'),
    Cor('vinho', 'Vinho'),
    Cor('feerico', 'Feérico'),
    Cor('obsidiana', 'Obsidiana'),
]}


def opcoes_de_cor():
    """As opções do campo no banco. É uma função para uma cor nova não pedir migração."""
    return [(cor.slug, cor.nome) for cor in CORES.values()]
