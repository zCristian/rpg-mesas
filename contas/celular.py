"""O celular para avisos: como a pessoa escreve, como fica guardado e como aparece.

Guardado só com números e com o código do país (5547999998888), que é como o
wa.me precisa. Sem confirmação por SMS: um número errado só faz o aviso não
chegar (2026-12-25).
"""

import re

from django import forms
from django.core.exceptions import ValidationError

AJUDA = 'Só a equipe da loja usa, para avisar sobre as suas mesas.'


def normalizar(texto):
    """"(47) 99999-8888" → "5547999998888"; "" → "". Com + e outro país, aceita como veio."""
    numeros = re.sub(r'\D', '', texto)
    if not texto.strip():
        return ''
    if texto.strip().startswith('+') and not numeros.startswith('55'):
        if 8 <= len(numeros) <= 15:
            return numeros
        raise ValidationError('Confira o número: ele precisa do código do país.')
    if len(numeros) == 13 and numeros.startswith('55'):
        numeros = numeros[2:]
    numeros = numeros.removeprefix('0')
    if not re.fullmatch(r'[1-9][1-9]9\d{8}', numeros):  # DDD, 9 e mais 8 números
        raise ValidationError('Escreva o DDD e o número, como (47) 99999-9999.')
    return f'55{numeros}'


def formatar(celular):
    """"5547999998888" → "(47) 99999-8888"."""
    if len(celular) == 13 and celular.startswith('55'):
        return f'({celular[2:4]}) {celular[4:9]}-{celular[9:]}'
    return f'+{celular}' if celular else ''


class CampoCelular(forms.CharField):
    widget = forms.TextInput(attrs={'type': 'tel', 'autocomplete': 'tel', 'placeholder': '(47) 99999-9999'})

    def __init__(self, **kwargs):
        super().__init__(**{'label': 'Celular', 'max_length': 25} | kwargs)

    def prepare_value(self, valor):
        # O que veio do banco aparece com parênteses e traço; o que a pessoa digitou fica como está.
        return formatar(valor) if valor and valor.isdigit() and len(valor) > 11 else valor

    def clean(self, valor):
        return normalizar(super().clean(valor))


class CelularForm(forms.Form):
    """A pergunta na página da mesa."""

    celular = CampoCelular(label='Seu celular', help_text=AJUDA, error_messages={'required': 'Escreva o seu celular.'})
