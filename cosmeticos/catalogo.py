"""O que existe para escolher. Fica no código, e não no banco: uma novidade é um
item aqui e o desenho dela, sem migração. A cor é desenhada no CSS; o padrão
simples e a borda, em desenhos/<slug>.json (caminhos de SVG); o temático, em
static/img/temas/<slug>.svg, com as cores da lateral em desenhos/temas.json.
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


@dataclass
class Padrao:
    """O padrão simples: o segundo tom da cor da pessoa, sobre a face da peça."""

    slug: str
    nome: str

    @cached_property
    def desenho(self):
        dados = json.loads((DESENHOS / f'{self.slug}.json').read_text())
        if 'risca' in dados:
            return format_html('<path class="peca-risca" d="{}" stroke-width="{}"/>', dados['d'], dados['risca'])
        return format_html('<path class="peca-trama" d="{}"/>', dados['d'])


PADROES = {padrao.slug: padrao for padrao in [
    Padrao('listras', 'Listras'),
    Padrao('divisas', 'Divisas'),
    Padrao('xadrez', 'Xadrez'),
    Padrao('losangos', 'Losangos'),
    Padrao('escamas', 'Escamas'),
    Padrao('tijolos', 'Tijolos'),
    Padrao('cata-vento', 'Cata-vento'),
]}


@dataclass(frozen=True)
class Tema:
    """O padrão temático: um desenho com cores próprias, no lugar da cor da pessoa."""

    slug: str
    nome: str
    grupo: str

    @property
    def arquivo(self):
        return f'img/temas/{self.slug}.svg'

    @property
    def estilo(self):
        """A lateral, e o tom mais escuro dela, para o CSS (.peca-com-tema)."""
        cores = CORES_DOS_TEMAS[self.slug]
        return f"--tema-lado: {cores['lado']}; --tema-fundo: {cores['fundo']}"


CORES_DOS_TEMAS = json.loads((DESENHOS / 'temas.json').read_text())
TEMAS = {tema.slug: tema for tema in [
    Tema('mimico', 'Mímico', 'Boca aberta'),
    Tema('dragao', 'Dragão', 'Boca aberta'),
    Tema('ciclope', 'Ciclope', 'Boca aberta'),
    Tema('zumbi', 'Zumbi', 'Boca aberta'),
    Tema('planta', 'Planta', 'Boca aberta'),
    Tema('lanterna', 'Lanterna', 'Boca aberta'),
    Tema('caixa', 'Caixa', 'Quina'),
    Tema('masmorra', 'Masmorra', 'Quina'),
    Tema('escada', 'Escada', 'Quina'),
    Tema('estante', 'Estante', 'Quina'),
    Tema('pilha', 'Pilha', 'Quina'),
    Tema('castelo', 'Castelo', 'Quina'),
    Tema('maos', 'Mãos', 'Meio da mesa'),
    Tema('cafe', 'Café', 'Meio da mesa'),
    Tema('pizza', 'Pizza', 'Meio da mesa'),
    Tema('cartas', 'Cartas', 'Meio da mesa'),
    Tema('dados', 'Dados', 'Meio da mesa'),
    Tema('gato', 'Gato', 'Meio da mesa'),
]}


def opcoes_de_padrao():
    return [('', 'Liso'), *((p.slug, p.nome) for p in (*PADROES.values(), *TEMAS.values()))]


@dataclass
class Moldura:
    """O anel em volta da peça. O desenho fica em desenhos/<slug>.json, tirado do canvas."""

    slug: str
    nome: str

    @cached_property
    def _desenho(self):
        return json.loads((DESENHOS / f'{self.slug}.json').read_text())

    @property
    def anel(self):
        return self._desenho['anel']

    @property
    def lado(self):
        return self._desenho['lado']

    @cached_property
    def textura(self):
        """Sobre o anel, recortada na forma da peça."""
        return _caminhos(self._desenho['textura'])

    @cached_property
    def frente(self):
        """Por cima de tudo: os rebites do aço."""
        return _caminhos(self._desenho['frente'])


def _caminhos(camadas):
    return format_html_join('', '<path d="{}" fill="{}"{}/>', (
        (c['d'], c.get('cor', 'none'),
         format_html(' stroke="{}" stroke-width="{}"', c['traco'], c.get('largura', 1)) if 'traco' in c else '')
        for c in camadas
    ))


# As 10 primeiras do canvas (página "A borda evolui"); as outras 10 já estão desenhadas lá.
MOLDURAS = {moldura.slug: moldura for moldura in [
    Moldura('ferro', 'Ferro'),
    Moldura('aco', 'Aço'),
    Moldura('abismo', 'Abismo'),
    Moldura('corda', 'Corda'),
    Moldura('couraca', 'Couraça'),
    Moldura('brasa', 'Brasa'),
    Moldura('pedra', 'Pedra'),
    Moldura('veludo', 'Veludo'),
    Moldura('cipo', 'Cipó'),
    Moldura('casca', 'Casca'),
]}
LINHA = 'linha'  # só uma linha, dentro da peça; não vai com o temático, porque riscaria o desenho
SIMPLES = 'simples'  # o anel na cor da própria peça


def opcoes_de_moldura():
    return [('', 'Nenhuma'), (LINHA, 'Linha'), (SIMPLES, 'Dupla'), *((m.slug, m.nome) for m in MOLDURAS.values())]
