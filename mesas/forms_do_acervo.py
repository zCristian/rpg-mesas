"""Formulários do acervo: a busca de quem joga e o que a equipe preenche."""

from django import forms

from config.palavras import sem_palavra_impropria

from .acervo import NOME_MAXIMO
from .models import JogoDaLoja


class PerguntasForm(forms.Form):
    """"O que dá para jogar?": quantos somos, quanto tempo temos e se alguém está começando."""

    pessoas = forms.IntegerField(label='Quantas pessoas', min_value=1, max_value=30, initial=4,
                                 widget=forms.NumberInput(attrs={'inputmode': 'numeric'}))
    tempo = forms.TypedChoiceField(label='Quanto tempo', coerce=int, empty_value=None, required=False, initial='120', widget=forms.RadioSelect,
                                   choices=[('60', '1 hora'), ('120', '2 horas'), ('', 'Sem pressa')])
    comecando = forms.ChoiceField(label='Alguém está começando?', initial='sim', widget=forms.RadioSelect,
                                  choices=[('sim', 'Sim'), ('nao', 'Não')])

    def filtros(self):
        """Os argumentos do acervo.procurar; com algo que não dá para entender, os das respostas sugeridas."""
        if not (self.is_bound and self.is_valid()):
            return {'pessoas': 4, 'minutos': 120, 'facil': True}
        dados = self.cleaned_data
        return {'pessoas': dados['pessoas'], 'minutos': dados['tempo'], 'facil': dados['comecando'] == 'sim'}


class BuscaForm(forms.Form):
    """A lista inteira, com busca e filtros."""

    busca = forms.CharField(label='Buscar um jogo', required=False, max_length=60,
                            widget=forms.TextInput(attrs={'type': 'search', 'placeholder': 'Buscar um jogo', 'autocomplete': 'off'}))
    pessoas = forms.TypedChoiceField(label='Quantas pessoas', coerce=int, empty_value=None, required=False, initial='', widget=forms.RadioSelect,
                                     choices=[('', 'Todos'), *((str(n), str(n)) for n in range(2, 6)), ('6', '6+')])
    hora = forms.BooleanField(label='Até 1 hora', required=False)
    facil = forms.BooleanField(label='Fácil de aprender', required=False)

    def filtros(self):
        if not (self.is_bound and self.is_valid()):
            return {}
        dados = self.cleaned_data
        return {'busca': dados['busca'], 'pessoas': dados['pessoas'], 'ou_mais': dados['pessoas'] == 6,
                'minutos': 60 if dados['hora'] else None, 'facil': dados['facil']}


class FichaForm(forms.ModelForm):
    class Meta:
        model = JogoDaLoja
        fields = ['copias', 'pessoas_de', 'pessoas_ate', 'minutos', 'dificuldade']
        labels = {'pessoas_de': 'Pessoas, de', 'minutos': 'Quantos minutos dura'}
        help_texts = {'dificuldade': 'Leve e Médio-leve aparecem para quem está começando.'}
        widgets = {campo: forms.NumberInput(attrs={'inputmode': 'numeric'}) for campo in ('copias', 'pessoas_de', 'pessoas_ate', 'minutos')}


class JogoNovoForm(FichaForm):
    nome = forms.CharField(label='Nome do jogo', max_length=NOME_MAXIMO, validators=[sem_palavra_impropria],
                           error_messages={'required': 'Escreva o nome do jogo.'})
    field_order = ['nome']


class ColarForm(forms.Form):
    lista = forms.CharField(label='Jogos', max_length=40000, strip=False, error_messages={'required': 'Cole pelo menos um jogo.'},
                            help_text='Um jogo por linha. Se houver mais de uma cópia, ponha o número no fim: Catan 2.',
                            widget=forms.Textarea(attrs={'rows': 9, 'placeholder': 'Azul\nCatan 2\nDixit'}))

    def clean_lista(self):
        texto = self.cleaned_data['lista']
        if not texto.strip():
            raise forms.ValidationError(self.fields['lista'].error_messages['required'])
        sem_palavra_impropria(texto)
        return texto
