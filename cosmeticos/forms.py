from django import forms

from . import etapas
from .aparencia import montar
from .catalogo import SIMPLES, SO_A_LINHA, opcoes_de_adereco, opcoes_de_cor, opcoes_de_moldura, opcoes_de_titulo
from .models import Escolha

COR_PADRAO = 'roxo'
SEGUEM_O_TITULO = ('', SIMPLES, SO_A_LINHA)  # opções cujo desenho muda com o título marcado


class PecaForm(forms.Form):
    """O que a pessoa escolhe para a peça dela. A moldura e o adereço só existem
    depois da etapa em que chegam: antes, nem aparecem ("sem cadeado", nota 11).

    Quem nunca escolheu vê marcado o que já tem: o roxo, sem título.
    """

    cor = forms.ChoiceField(label='Cor', choices=opcoes_de_cor, required=False, widget=forms.RadioSelect)
    titulo = forms.ChoiceField(label='Título', choices=opcoes_de_titulo, required=False, widget=forms.RadioSelect)
    moldura = forms.ChoiceField(label='Moldura', choices=opcoes_de_moldura, required=False, widget=forms.RadioSelect)
    adereco = forms.ChoiceField(label='Adereço', choices=opcoes_de_adereco, required=False, widget=forms.RadioSelect)

    def __init__(self, *args, escolha=None, mesas=0, letra='', **kwargs):
        self.mesas, self.letra = mesas, letra
        escolha = escolha or Escolha()
        super().__init__(*args, **kwargs)
        etapa = etapas.etapa_com(mesas)
        if etapa < etapas.MOLDURA:
            del self.fields['moldura']
        if etapa < etapas.ADERECO:
            del self.fields['adereco']
        self.atual = {}
        for nome, campo in self.fields.items():
            valor = getattr(escolha, nome)
            if valor not in dict(campo.choices):  # nunca escolheu, ou saiu do catálogo
                valor = COR_PADRAO if nome == 'cor' else ''
            self.atual[nome] = campo.initial = valor

    def salvar(self, pessoa):
        """Grava só o que mudou: abrir e salvar sem mexer não conta como escolher."""
        novo = {nome: self.cleaned_data[nome] for nome in self.fields if nome in self.data}
        if any(novo[nome] != self.atual[nome] for nome in novo):
            Escolha.objects.update_or_create(usuario=pessoa, defaults=novo)

    @property
    def marcado(self):
        """O que está marcado agora: o que a pessoa acabou de tocar ou, sem isso, o que está salvo."""
        marcado = {**self.atual}
        if self.is_bound and self.is_valid():
            marcado.update({nome: self.cleaned_data[nome] for nome in self.fields if nome in self.data})
        return marcado

    def aparencia(self):
        """A peça grande, com o que está marcado."""
        return montar(**self.marcado, mesas=self.mesas)

    def as_etapas(self):
        """As três etapas do título marcado, para quem ainda não chegou à última."""
        if etapas.etapa_com(self.mesas) == etapas.ADERECO:
            return []
        so_o_conjunto = {'cor': self.marcado['cor'], 'titulo': self.marcado['titulo']}
        return [{'na_mesa': mesa, 'aparencia': montar(**so_o_conjunto, mesas=mesa), 'chegou': self.mesas >= mesa}
                for mesa in etapas.CHEGA_NA.values()]

    def abas(self):
        """Cada campo com as opções desenhadas. A cor delas vem da página, que muda com a cor marcada."""
        tudo = etapas.CHEGA_NA[etapas.ADERECO]
        titulo = self.marcado['titulo']
        desenhar = {
            'cor': lambda v: montar(cor=v),
            'titulo': lambda v: montar(titulo=v, mesas=tudo),
            'moldura': lambda v: montar(titulo=titulo, moldura=v, mesas=etapas.CHEGA_NA[etapas.MOLDURA]),
            'adereco': lambda v: montar(titulo=titulo, moldura=SIMPLES, adereco=v, mesas=tudo),
        }
        return [
            {'campo': campo, 'opcoes': [
                {'radio': radio, 'segue_o_titulo': campo.name in ('moldura', 'adereco') and radio.data['value'] in SEGUEM_O_TITULO,
                 'aparencia': desenhar[campo.name](radio.data['value'])} for radio in campo
            ]}
            for campo in self
        ]
