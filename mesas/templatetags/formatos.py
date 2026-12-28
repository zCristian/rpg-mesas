"""Filtros de formatação para os templates: {% load formatos %}.

As funções estão em mesas/formatos.py (os textos do WhatsApp usam as mesmas).
Ex.: {{ mesa.inicio|hora }} → "19h"; {{ valor|reais }} → "R$ 16".
"""

from django import template
from django.templatetags.static import static

from mesas import formatos

register = template.Library()

register.filter('hora', formatos.hora)
register.filter('duracao', formatos.duracao)
register.filter('reais', formatos.reais)
register.filter('numero_em_reais', formatos.numero_em_reais)
register.filter('vagas', formatos.vagas)
register.filter('custo_resumido', formatos.custo_resumido)  # {{ mesa|custo_resumido }}
register.filter('dia_e_data', formatos.dia_e_data)
register.filter('dia_e_mes', formatos.dia_e_mes)
register.filter('dia_da_semana', lambda data: formatos.DIAS_CURTOS[data.weekday()])  # Seg
register.filter('data_passada', formatos.data_passada)  # 20/12 ou 20/12/2025
register.filter('nome_do_dia', formatos.nome_do_dia)  # Segunda
register.filter('dia_curto', formatos.dia_curto)  # Seg 26/11
register.filter('rotulo_do_dia', formatos.rotulo_do_dia)  # {{ dia.data|rotulo_do_dia:hoje }}
register.filter('cobranca_da_loja', formatos.cobranca_da_loja)


@register.simple_tag(takes_context=True)
def static_absoluto(context, caminho):
    """Endereço completo (https://...) de um arquivo estático.

    A prévia do WhatsApp exige o endereço completo da imagem; o {% static %}
    sozinho dá só o caminho (/static/...).
    """
    return context['request'].build_absolute_uri(static(caminho))
