"""A peça da pessoa fora das listas das views: {% load cosmeticos %}."""

from django import template

from cosmeticos.aparencia import vestir

register = template.Library()


@register.filter
def vestida(pessoa):
    """A mesma pessoa, com a `aparencia` dela. Para o topo do site, que está em
    todas as páginas: {% with eu=user|vestida %}. Se a view já a vestiu, não
    consulta de novo; com os cosméticos desligados, não faz nada.

    Só para uma pessoa: numa lista, a view chama vestir() e faz uma consulta só.
    """
    if not hasattr(pessoa, 'aparencia'):
        vestir([pessoa])
    return pessoa
