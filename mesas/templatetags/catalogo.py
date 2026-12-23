"""O filtro do catálogo de componentes (mesas/componentes.html).

    {% filter codigo %}{% verbatim %}<c-avatar :pessoa="user" />{% endverbatim %}{% endfilter %}

O {% verbatim %} faz o Django (e o cotton, que pula esses blocos) deixar o texto
como está, sem trocar {{ }} nem a tag <c-...>; o filtro tira o recuo comum
das linhas e escapa o HTML, para o código aparecer na tela em vez de virar o
componente.
"""

import textwrap

from django import template
from django.utils.html import escape

register = template.Library()


@register.filter
def codigo(texto):
    return escape(textwrap.dedent(texto).strip())
