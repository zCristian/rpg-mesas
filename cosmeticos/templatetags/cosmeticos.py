"""A peça da pessoa fora das listas das views: {% load cosmeticos %}."""

from copy import copy

from django import template

from cosmeticos.aparencia import montar, vestir

register = template.Library()


@register.filter
def vestida(pessoa):
    """A mesma pessoa, com a `aparencia` dela, só na cor: a peça do topo do site é
    pequena demais para a borda. {% with eu=user|vestida %}. Se a view já a
    vestiu, não consulta de novo; com os cosméticos desligados, não faz nada.

    Só para uma pessoa: numa lista, a view chama vestir() e faz uma consulta só.
    """
    if not hasattr(pessoa, 'aparencia'):
        vestir([pessoa])
    if not hasattr(pessoa, 'aparencia'):
        return pessoa
    so_a_cor = copy(pessoa)  # a página continua com a borda
    so_a_cor.aparencia = montar(cor=pessoa.aparencia.cor)
    return so_a_cor


@register.filter
def aparencia_ou(pessoa, aparencia):
    """A aparência pronta (a tela de escolher) ou a da pessoa; None é a peça padrão."""
    return aparencia or getattr(pessoa, 'aparencia', None)
