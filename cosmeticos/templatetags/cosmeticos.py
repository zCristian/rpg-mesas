"""A peça da pessoa fora das listas das views: {% load cosmeticos %}."""

from copy import copy
from dataclasses import replace

from django import template

from cosmeticos.aparencia import vestir

register = template.Library()


@register.filter
def vestida(pessoa):
    """A mesma pessoa, com a `aparencia` dela, sem a borda: a peça do topo do site é
    pequena demais para ela. {% with eu=user|vestida %}. Se a view já a
    vestiu, não consulta de novo; com os cosméticos desligados, não faz nada.

    Só para uma pessoa: numa lista, a view chama vestir() e faz uma consulta só.
    """
    if not hasattr(pessoa, 'aparencia'):
        vestir([pessoa])
    if not hasattr(pessoa, 'aparencia'):
        return pessoa
    sem_borda = copy(pessoa)  # a página continua com ela
    sem_borda.aparencia = replace(pessoa.aparencia, linha=False, simples=False, moldura=None)
    return sem_borda


@register.filter
def aparencia_ou(pessoa, aparencia):
    """A aparência pronta (a tela de escolher) ou a da pessoa; None é a peça padrão."""
    return aparencia or getattr(pessoa, 'aparencia', None)
