"""{% load destino %}: a mesa para onde a pessoa volta depois de entrar no site."""

from urllib.parse import urlsplit

from django import template
from django.urls import Resolver404, resolve

from mesas import services
from mesas.models import Mesa

register = template.Library()


@register.simple_tag
def mesa_de_destino(endereco):
    """A mesa do "next" da tela de entrar ("/m/12/" ou o check-in dela), ou None.

    Ex.: {% mesa_de_destino redirect_field_value as mesa %}
    """
    try:
        partes = urlsplit(endereco or '')
        rota = resolve(partes.path)
    except (ValueError, Resolver404):
        return None
    if partes.netloc or rota.view_name not in ('mesas:mesa', 'mesas:checkin'):
        return None
    return Mesa.objects.select_related('loja', 'jogo').filter(pk=rota.kwargs['pk']).first()


@register.simple_tag
def acao_na_mesa_de_destino(endereco, usuario):
    """O botão que espera a pessoa na página da mesa ("entrar", "espera"...), ou "".

    Só para a página da mesa: quem volta para o check-in já tem a resposta lá.
    """
    mesa = mesa_de_destino(endereco)
    if mesa is None or urlsplit(endereco).path != mesa.get_absolute_url():
        return ''
    mesa = Mesa.objects.select_related('loja').com_contagens().get(pk=mesa.pk)
    return services.participacao_na_mesa(mesa, usuario, services.estado_da_mesa(mesa)).acao or ''
