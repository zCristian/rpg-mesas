from django import forms

from .aparencia import montar
from .catalogo import LINHA, PADROES, TEMAS, opcoes_de_cor, opcoes_de_moldura, opcoes_de_padrao
from .models import Escolha

COR_PADRAO = 'roxo'


class PecaForm(forms.Form):
    """O que a pessoa escolhe para a peça dela, livre desde o primeiro dia: ou a cor,
    com um padrão simples ou lisa, ou um temático; e a borda.

    Quem nunca escolheu vê marcado o que já tem: o roxo liso, sem borda.
    """

    cor = forms.ChoiceField(label='Cor', choices=opcoes_de_cor, required=False, widget=forms.RadioSelect)
    padrao = forms.ChoiceField(label='Padrão', choices=opcoes_de_padrao, required=False, widget=forms.RadioSelect)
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
        if self.atual['padrao'] in TEMAS:  # nenhuma cor marcada: tocar em qualquer uma volta aos simples
            self.fields['cor'].initial = None

    def clean(self):
        dados = super().clean()
        if dados.get('padrao') in TEMAS and dados.get('moldura') == LINHA:
            dados['moldura'] = ''  # a linha riscaria o desenho
        return dados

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

    def _grupo(self, tipo, titulo, nome, slugs=None):
        """As opções de um campo, já desenhadas. O que falta em cada uma (a cor dos
        padrões simples, o desenho das bordas) vem da página, que muda com o que está marcado."""
        campo = self[nome]
        return {'tipo': tipo, 'titulo': titulo, 'campo': campo, 'opcoes': [
            {'radio': radio, 'aparencia': montar(**{nome: radio.data['value']})}
            for radio in campo if slugs is None or radio.data['value'] in slugs
        ]}

    def abas(self):
        grupos = dict.fromkeys(tema.grupo for tema in TEMAS.values())
        return [
            {'nome': 'Simples', 'grupos': [
                self._grupo('cor', 'Cor', 'cor'),
                self._grupo('padrao', 'Padrão', 'padrao', {'', *PADROES}),
            ]},
            {'nome': 'Temáticos', 'aberta': self.marcado['padrao'] in TEMAS, 'grupos': [
                self._grupo('tema', grupo, 'padrao', {tema.slug for tema in TEMAS.values() if tema.grupo == grupo})
                for grupo in grupos
            ]},
            {'nome': 'Borda', 'grupos': [
                {**self._grupo('moldura', 'Borda', 'moldura'), 'tema': self.aparencia().tema},
            ]},
        ]
