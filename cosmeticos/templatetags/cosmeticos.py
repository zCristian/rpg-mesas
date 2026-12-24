"""A peça da pessoa fora das listas das views: {% load cosmeticos %}."""

from copy import copy

from django import template
from django.conf import settings

from cosmeticos.aparencia import evolucao, montar, vestir

register = template.Library()


@register.filter
def vestida(pessoa):
    """A mesma pessoa, com a `aparencia` dela, só na cor: a peça do topo do site é
    pequena demais para a borda. {% with eu=user|vestida %}. Se a view já a
    vestiu, não consulta de novo; com os cosméticos desligados, não faz nada.

    Só para uma pessoa: numa lista, a view chama vestir() e faz uma consulta só.
    """
    if hasattr(pessoa, 'aparencia'):
        com_borda, pessoa = pessoa, copy(pessoa)  # a página continua com a borda
        pessoa.aparencia = montar(cor=com_borda.aparencia.cor)
    else:
        vestir([pessoa], com_borda=False)
    return pessoa


@register.filter
def aparencia_ou(pessoa, aparencia):
    """A aparência pronta (a tela de escolher) ou a da pessoa; None é a peça padrão."""
    return aparencia or getattr(pessoa, 'aparencia', None)


@register.inclusion_tag('cosmeticos/borda_evoluiu.html', takes_context=True)
def borda_evoluiu(context):
    """O aviso de que a borda evoluiu, uma vez por etapa. Vai nas páginas por onde a
    pessoa volta ao site: a inicial, Minhas mesas e o perfil."""
    request = context['request']
    if not settings.COSMETICOS or not request.user.is_authenticated:
        return {}
    return {'evoluiu': evolucao(request.user), 'letra': request.user.inicial, 'request': request,
            'csrf_token': context.get('csrf_token')}
