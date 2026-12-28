"""Formulários do acervo: a busca de quem joga e o que a equipe preenche."""

from django import forms

from config.palavras import sem_palavra_impropria

from .acervo import NOME_MAXIMO
from .models import Jogo, JogoDaLoja, conferir_tags


class PerguntasForm(forms.Form):
    """"O que jogar?": quantos somos, quanto tempo temos e se alguém está começando."""

    pessoas = forms.IntegerField(label='Quantas pessoas', required=False, min_value=1, max_value=30, initial=4,
                                 widget=forms.NumberInput(attrs={'inputmode': 'numeric'}))
    tempo = forms.TypedChoiceField(label='Quanto tempo', coerce=int, empty_value=None, required=False, initial='120', widget=forms.RadioSelect,
                                   choices=[('60', '1 hora'), ('120', '2 horas'), ('', 'Sem pressa')])
    comecando = forms.ChoiceField(label='Alguém está começando?', required=False, initial='sim', widget=forms.RadioSelect,
                                  choices=[('sim', 'Sim'), ('nao', 'Não')])


class BuscaForm(PerguntasForm):
    """Tudo o que filtra os jogos da loja, lido do endereço: a busca, a tag e as respostas."""

    busca = forms.CharField(required=False, max_length=60)
    tag = forms.ChoiceField(required=False, choices=Jogo.Tag.choices)

    def filtros(self):
        """Os argumentos do acervo.filtrar que estão ligados. O que não dá para entender não filtra."""
        self.is_valid()  # o cleaned_data guarda só os campos válidos
        dados = self.cleaned_data
        filtros = {'busca': dados.get('busca'), 'tag': dados.get('tag'), 'pessoas': dados.get('pessoas'),
                   'minutos': dados.get('tempo'), 'facil': dados.get('comecando') == 'sim'}
        return {nome: valor for nome, valor in filtros.items() if valor}


class TagsField(forms.MultipleChoiceField):
    """Uma peça por tag, e até 2 marcadas (também no admin)."""

    widget = forms.CheckboxSelectMultiple
    default_validators = [conferir_tags]

    def __init__(self, **opcoes):
        super().__init__(**{'label': 'Estilo', 'choices': Jogo.Tag.choices, 'required': False,
                            'help_text': f'Até {Jogo.MAXIMO_DE_TAGS}.'} | opcoes)


class FichaForm(forms.ModelForm):
    """A ficha é da loja; a descrição e as tags são do jogo, e só aparecem onde ele ainda não tem."""

    descricao = forms.CharField(
        label='Descrição', required=False, max_length=Jogo._meta.get_field('descricao').max_length, validators=[sem_palavra_impropria],
        help_text='Uma frase sua, sem copiar a da caixa. Vale para todas as lojas: depois de salvar, só o Vai Rolar muda.',
        widget=forms.TextInput(attrs={'placeholder': 'Ex.: Junte cartas e ligue cidades de trem.'}))
    tags = TagsField(help_text=f'Até {Jogo.MAXIMO_DE_TAGS}. Também vale para todas as lojas.')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.jogo_id:
            for campo in ('descricao', 'tags'):
                if getattr(self.instance.jogo, campo):
                    del self.fields[campo]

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
