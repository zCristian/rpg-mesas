"""O que existe para escolher. Fica no código, e não no banco: uma novidade é um
item aqui e o desenho dela, sem migração. A cor é desenhada no CSS; o título,
em desenhos/<slug>.json (o anel da moldura e o adereço, em caminhos de SVG).

O banco guarda só o `slug` escolhido. Por isso um slug publicado não muda de nome.
Se um item sair daqui, quem o usava volta ao padrão do site (ver aparencia.py).
"""

import json
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from django.utils.html import format_html, format_html_join

DESENHOS = Path(__file__).parent / 'desenhos'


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


@dataclass(frozen=True)
class Moldura:
    """O anel em volta da peça. `anel` e `lado` são cores; o resto, caminhos de SVG prontos."""

    anel: str
    lado: str
    atras: str = ''
    textura: str = ''  # sobre o anel, recortada na forma da peça
    frente: str = ''


@dataclass(frozen=True)
class Adereco:
    """O que sai da peça: chifres, chapéu, asas."""

    atras: str = ''
    frente: str = ''


@dataclass
class Titulo:
    """Quem a pessoa quer ser, e a borda que vem junto."""

    slug: str
    nome: str
    lugar: str
    nome_da_moldura: str
    nome_do_adereco: str
    linha: str  # a cor da linha, a primeira borda
    placa: str  # o fundo do nome, no perfil (a letra é branca)

    @cached_property
    def _desenho(self):
        return json.loads((DESENHOS / f'{self.slug}.json').read_text())

    @cached_property
    def moldura(self):
        d = self._desenho['moldura']
        return Moldura(d['anel'], d['lado'], *(_caminhos(d[parte]) for parte in ('atras', 'textura', 'frente')))

    @cached_property
    def adereco(self):
        d = self._desenho['adereco']
        return Adereco(*(_caminhos(d[parte]) for parte in ('atras', 'frente')))


def _caminhos(camadas):
    return format_html_join('', '<path d="{}" fill="{}"{}/>', (
        (c['d'], c.get('cor', 'none'),
         format_html(' stroke="{}" stroke-width="{}"', c['traco'], c.get('largura', 1)) if 'traco' in c else '')
        for c in camadas
    ))


# Os 5 primeiros lugares do canvas (página "A borda evolui"), com 2 títulos cada.
# Os outros 5 já estão desenhados lá, para lançar aos poucos.
TITULOS = {titulo.slug: titulo for titulo in [
    Titulo('raid-boss', 'Raid Boss', 'Masmorra', 'Ferro', 'Chifres', '#ff958c', '#3b3659'),
    Titulo('protagonista', 'Protagonista', 'Masmorra', 'Aço', 'Penacho', '#dbe0ee', '#565c78'),
    Titulo('kraken', 'Kraken', 'Profundezas', 'Abismo', 'Tentáculos', '#ffa3c0', '#0d4668'),
    Titulo('pirata', 'Pirata', 'Profundezas', 'Corda', 'Chapéu de pirata', '#f3cf88', '#7a5128'),
    Titulo('dragao', 'Dragão', 'Vulcão', 'Couraça', 'Crista', '#ffb573', '#a8262f'),
    Titulo('piromante', 'Piromante', 'Vulcão', 'Brasa', 'Chamas', '#ffc06a', '#34182a'),
    Titulo('gargula', 'Gárgula', 'Castelo', 'Pedra', 'Asas', '#c9ccdf', '#50536c'),
    Titulo('realeza', 'Realeza', 'Castelo', 'Veludo', 'Coroa', '#f8d572', '#6d2a8c'),
    Titulo('curupira', 'Curupira', 'Floresta', 'Cipó', 'Cabelo de fogo', '#a5e6a0', '#174a2b'),
    Titulo('druida', 'Druida', 'Floresta', 'Casca', 'Galhada', '#e0bd99', '#8a6040'),
]}

# Vazio, na moldura e no adereço, é "o do título": quem troca de título troca o conjunto.
SO_A_LINHA = 'linha'
SIMPLES = 'simples'  # o anel na cor da peça, o de quem não tem título
NENHUM = 'nenhum'


def opcoes_de_titulo():
    return [('', 'Sem título'), *((t.slug, t.nome) for t in TITULOS.values())]


def opcoes_de_moldura():
    return [('', 'Do título'), (SO_A_LINHA, 'Só a linha'), (SIMPLES, 'Simples'),
            *((t.slug, t.nome_da_moldura) for t in TITULOS.values())]


def opcoes_de_adereco():
    return [('', 'Do título'), (NENHUM, 'Nenhum'), *((t.slug, t.nome_do_adereco) for t in TITULOS.values())]
