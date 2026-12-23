"""Campos de formulário com as classes do Bootstrap.

O componente <c-campo :campo="form.titulo" /> (templates/cotton/campo.html) usa os dois;
{{ campo|controle }} dá só o <input>/<select> com a classe certa.
"""

from django import forms, template

register = template.Library()


@register.filter
def controle(campo):
    """O widget do campo com form-control, form-select ou form-check-input (e is-invalid)."""
    widget = campo.field.widget
    if isinstance(widget, forms.CheckboxInput):
        classe = 'form-check-input'
    elif isinstance(widget, (forms.RadioSelect, forms.CheckboxSelectMultiple)):
        classe = ''
    elif isinstance(widget, forms.Select):
        classe = 'form-select'
    else:
        classe = 'form-control'
    if campo.errors:
        classe += ' is-invalid'
    classes = f"{widget.attrs.get('class', '')} {classe}".strip()
    return campo.as_widget(attrs={'class': classes} if classes else None)


@register.filter
def e_caixa(campo):
    """Caixinha de marcar: o rótulo vai depois dela."""
    return isinstance(campo.field.widget, forms.CheckboxInput)


@register.filter
def e_escolha(campo):
    """Uma opção entre poucas (RadioSelect): cada uma vira uma peça."""
    return isinstance(campo.field.widget, forms.RadioSelect)
