from django import forms

from .catalogo import CORES, opcoes_de_cor
from .models import Escolha

COR_PADRAO = 'roxo'


class PecaForm(forms.Form):
    """A cor da peça, no perfil. Quem nunca escolheu vê o roxo marcado, que é a peça que já tem."""

    # Não é obrigatória: uma página aberta de antes, sem as cores, ainda salva o nome.
    cor = forms.ChoiceField(label='Cor da sua peça', choices=opcoes_de_cor, required=False, widget=forms.RadioSelect)

    def __init__(self, *args, atual='', **kwargs):
        self.atual = atual if atual in CORES else COR_PADRAO
        super().__init__(*args, initial={'cor': self.atual}, **kwargs)

    def salvar(self, pessoa):
        """Grava só o que mudou: salvar o nome não conta como escolher uma cor."""
        cor = self.cleaned_data['cor']
        if cor and cor != self.atual:
            Escolha.objects.update_or_create(usuario=pessoa, defaults={'cor': cor})
