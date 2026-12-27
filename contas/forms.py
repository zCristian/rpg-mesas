"""Formulários de conta: o cadastro por e-mail (allauth) e o perfil."""

from django import forms
from django.contrib.auth import get_user_model

from config.palavras import sem_palavra_impropria
from mesas.services import mesas_marcadas

from .celular import AJUDA, CampoCelular


class CadastroForm(forms.Form):
    """Campos a mais no cadastro por e-mail do allauth (ACCOUNT_SIGNUP_FORM_CLASS).

    Sem senha: o e-mail é confirmado por um código. Quem entra pelo Google
    não passa por aqui; o nome vem do Google.
    """

    first_name = forms.CharField(label='Nome', max_length=150, validators=[sem_palavra_impropria],
                                 widget=forms.TextInput(attrs={'autocomplete': 'given-name'}))
    last_name = forms.CharField(label='Sobrenome', max_length=150, validators=[sem_palavra_impropria],
                                widget=forms.TextInput(attrs={'autocomplete': 'family-name'}))

    def signup(self, request, user):
        user.first_name = self.cleaned_data['first_name'].strip()
        user.last_name = self.cleaned_data['last_name'].strip()
        user.save(update_fields=['first_name', 'last_name'])


class PerfilForm(forms.ModelForm):
    celular = CampoCelular(label='Celular (opcional)', required=False, help_text=f'{AJUDA} Para tirar, apague e salve.')

    class Meta:
        model = get_user_model()
        fields = ['first_name', 'last_name', 'celular']
        labels = {'first_name': 'Nome', 'last_name': 'Sobrenome'}
        help_texts = {'last_name': 'Nas mesas aparece só a inicial do sobrenome.'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['first_name'].required = True
        for nome in ('first_name', 'last_name'):
            self.fields[nome].validators.append(sem_palavra_impropria)

    def clean_celular(self):
        celular = self.cleaned_data['celular']
        if not celular and self.initial.get('celular') and mesas_marcadas(self.instance).exists():
            raise forms.ValidationError('Você organiza uma mesa marcada. Dá para tirar o celular depois que ela acabar.')
        return celular

    def save(self, commit=True):
        if 'celular' in self.changed_data:
            self.instance.celular_respondido = True  # também ao apagar: a página da mesa não pergunta de novo
        return super().save(commit)
