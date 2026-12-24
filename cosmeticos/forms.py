from django import forms

from .aparencia import montar
from .catalogo import opcoes_de_cor, opcoes_de_moldura
from .models import Escolha

COR_PADRAO = 'roxo'


class PecaForm(forms.Form):
    """O que a pessoa escolhe para a peça dela: a cor e a borda, livres desde o primeiro dia.

    Quem nunca escolheu vê marcado o que já tem: o roxo, sem borda.
    """

    cor = forms.ChoiceField(label='Cor', choices=opcoes_de_cor, required=False, widget=forms.RadioSelect)
    moldura = forms.ChoiceField(label='Borda', choices=opcoes_de_moldura, required=False, widget=forms.RadioSelect)

    def __init__(self, *args, escolha=None, letra='', **kwargs):
        self.letra = letra
        super().__init__(*args, **kwargs)
        self.atual = {}
        for nome, campo in self.fields.items():
            valor = getattr(escolha, nome, '')
            if valor not in dict(campo.choices):  # nunca escolheu, ou saiu do catálogo
                valor = COR_PADRAO if nome == 'cor' else ''
            self.atual[nome] = campo.initial = valor

    def _enviado(self):
        return {nome: self.cleaned_data[nome] for nome in self.fields if nome in self.data}

    def salvar(self, pessoa):
        """Grava só o que mudou: abrir e salvar sem mexer não conta como escolher."""
        novo = self._enviado()
        if any(novo[nome] != self.atual[nome] for nome in novo):
            Escolha.objects.update_or_create(usuario=pessoa, defaults=novo)

    @property
    def marcado(self):
        """O que a pessoa acabou de tocar ou, sem isso, o que está salvo."""
        return {**self.atual, **(self._enviado() if self.is_bound and self.is_valid() else {})}

    def aparencia(self):
        """A peça grande, com o que está marcado."""
        return montar(**self.marcado)

    def abas(self):
        """Cada campo com as opções desenhadas. A cor das bordas vem da página, que muda com a cor marcada."""
        return [
            {'campo': campo, 'opcoes': [
                {'radio': radio, 'aparencia': montar(**{campo.name: radio.data['value']})} for radio in campo
            ]}
            for campo in self
        ]
