"""Formulários da área da loja: mudar uma data e a semana normal (nota "16 - Área da loja").

Só montam os dados e mostram os erros; as regras (quem pode, as mesas no
caminho) ficam no services.py. As datas são uma lista, por mês, pelo mesmo
motivo do criar mesa: o calendário do navegador segue o idioma do aparelho.
"""

from datetime import date, time, timedelta

from django import forms
from django.core.exceptions import NON_FIELD_ERRORS
from django.utils import timezone

from config.palavras import sem_palavra_impropria

from .formatos import DIAS, dia_curto, hora_do_relogio
from .models import DataDiferente, EventoLoja, intervalo_no_dia

DIAS_A_FRENTE = 365
MESES = ['Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho',
         'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro']
# Das 6h às 5h30 da manhã seguinte: a loja pode fechar depois da meia-noite.
HORAS = [time(h % 24, m) for h in range(6, 30) for m in (0, 30)]


def _horas(*guardadas):
    """As opções de horário, com as já gravadas que não caem em meia hora (feitas no admin)."""
    todas = HORAS + sorted({h for h in guardadas if h not in HORAS})
    return [(h.isoformat('minutes'), hora_do_relogio(h)) for h in todas]


def _dias_por_mes(hoje):
    meses = {}
    for n in range(DIAS_A_FRENTE + 1):
        dia = hoje + timedelta(days=n)
        meses.setdefault(f'{MESES[dia.month - 1]} de {dia.year}', []).append((dia.isoformat(), dia_curto(dia)))
    return list(meses.items())


class DataDiferenteForm(forms.Form):
    de = forms.TypedChoiceField(label='De', coerce=date.fromisoformat)
    ate = forms.TypedChoiceField(label='Até', coerce=date.fromisoformat, required=False, empty_value=None)
    tipo = forms.ChoiceField(
        label='A loja fica', choices=DataDiferente.Tipo.choices, initial=DataDiferente.Tipo.FECHADA,
        widget=forms.RadioSelect,
    )
    das = forms.TypedChoiceField(label='Das', coerce=time.fromisoformat, choices=_horas(), initial='18:00', required=False)
    as_horas = forms.TypedChoiceField(label='Às', coerce=time.fromisoformat, choices=_horas(), initial='22:00', required=False)
    motivo = forms.CharField(
        label='Motivo (aparece na agenda)', max_length=40, required=False, validators=[sem_palavra_impropria],
        widget=forms.TextInput(attrs={'placeholder': 'Ex.: Feriado'}),
    )

    def __init__(self, *args, agora=None, **kwargs):
        super().__init__(*args, **kwargs)
        dias = _dias_por_mes(timezone.localdate(agora or timezone.now()))
        self.fields['de'].choices = dias
        self.fields['ate'].choices = [('', 'Só esse dia'), *dias]

    def clean(self):
        dados = super().clean()
        de, ate = dados.get('de'), dados.get('ate')
        if de and ate and ate < de:
            self.add_error('ate', 'Escolha um dia depois do primeiro.')
        if dados.get('tipo') in (DataDiferente.Tipo.PARTE, DataDiferente.Tipo.OUTRO):
            das, as_horas = dados.get('das'), dados.get('as_horas')
            if not das or not as_horas or das == as_horas:
                self.add_error('as_horas', 'Escolha outra hora.')
        return dados

    def diferente(self, loja):
        """A DataDiferente ainda não gravada, ou None se falta algum dado dela.

        Não importam o motivo nem a recusa do services: a lista de mesas continua na tela.
        """
        self.is_valid()
        if self.errors.keys() - {'motivo', NON_FIELD_ERRORS}:
            return None
        dados = self.cleaned_data
        fechada = dados['tipo'] == DataDiferente.Tipo.FECHADA
        return DataDiferente(
            loja=loja, tipo=dados['tipo'], de=dados['de'], ate=dados['ate'] or dados['de'],
            das=None if fechada else dados['das'], as_horas=None if fechada else dados['as_horas'],
            motivo=dados.get('motivo', '').strip(),
        )


class EventoForm(forms.Form):
    titulo = forms.CharField(
        label='Nome', max_length=40, validators=[sem_palavra_impropria],
        widget=forms.TextInput(attrs={'placeholder': 'Ex.: Torneio de Lorcana'}),
    )
    dia = forms.TypedChoiceField(label='Dia', coerce=date.fromisoformat)
    das = forms.TypedChoiceField(label='Das', coerce=time.fromisoformat, choices=_horas(), initial='19:00')
    as_horas = forms.TypedChoiceField(label='Às', coerce=time.fromisoformat, choices=_horas(), initial='22:00')
    semanas = forms.TypedChoiceField(label='Repete', coerce=int, initial=1, choices=[
        (1, 'Não, só nesse dia'), (4, 'Toda semana, por 4 semanas'), (12, 'Toda semana, por 3 meses'),
        (26, 'Toda semana, por 6 meses'),
    ])
    lugares = forms.IntegerField(
        label='Quantas pessoas ocupa', min_value=0,
        help_text='Esses lugares ficam fora das mesas nesse horário. Com 0, o evento só aparece na agenda.',
    )
    descricao = forms.CharField(
        label='Detalhe (aparece na agenda)', max_length=80, required=False, validators=[sem_palavra_impropria],
        widget=forms.TextInput(attrs={'placeholder': 'Ex.: Inscrições no balcão'}),
    )

    def __init__(self, *args, loja, agora=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.loja = loja
        self.fields['dia'].choices = _dias_por_mes(timezone.localdate(agora or timezone.now()))

    def clean_lugares(self):
        lugares = self.cleaned_data['lugares']
        if lugares > self.loja.lugares:
            raise forms.ValidationError(f'A loja tem {self.loja.lugares} lugares.')
        return lugares

    def clean(self):
        dados = super().clean()
        if dados.get('das') and dados.get('das') == dados.get('as_horas'):
            self.add_error('as_horas', 'Escolha outra hora.')
        return dados

    def evento(self):
        """O evento da primeira data, por gravar. Terminar antes de começar é no dia seguinte."""
        dados = self.cleaned_data
        inicio, fim = intervalo_no_dia(dados['dia'], dados['das'], dados['as_horas'])
        return EventoLoja(loja=self.loja, titulo=dados['titulo'], descricao=dados['descricao'], lugares=dados['lugares'],
                          inicio=inicio, fim=fim)


class SemanaForm(forms.Form):
    """Uma linha por dia: abre ou não, e das que horas às que horas."""

    def __init__(self, *args, loja, **kwargs):
        super().__init__(*args, **kwargs)
        atual = {h.dia: h for h in loja.horarios.all()}
        for dia, nome in enumerate(DIAS):
            h = atual.get(dia)
            abre, fecha = (h.abre, h.fecha) if h else (time(14), time(22))
            horas = _horas(abre, fecha)
            self.fields[f'aberta_{dia}'] = forms.BooleanField(label=nome, required=False, initial=h is not None)
            for campo, rotulo, valor in (('abre', 'abre às', abre), ('fecha', 'fecha às', fecha)):
                self.fields[f'{campo}_{dia}'] = forms.TypedChoiceField(
                    label=f'{nome}, {rotulo}', coerce=time.fromisoformat, choices=horas,
                    initial=valor.isoformat('minutes'), required=False,
                )

    @property
    def linhas(self):
        return [(self[f'aberta_{dia}'], self[f'abre_{dia}'], self[f'fecha_{dia}']) for dia in range(7)]

    def clean(self):
        dados = super().clean()
        for dia in range(7):
            abre, fecha = dados.get(f'abre_{dia}'), dados.get(f'fecha_{dia}')
            if dados.get(f'aberta_{dia}') and (not abre or not fecha or abre == fecha):
                self.add_error(f'fecha_{dia}', f'{DIAS[dia]}: escolha a hora de abrir e outra de fechar.')
        return dados

    def semana(self):
        """{0: (time(14), time(22)), ...}, só com os dias em que a loja abre."""
        dados = self.cleaned_data
        return {dia: (dados[f'abre_{dia}'], dados[f'fecha_{dia}']) for dia in range(7) if dados[f'aberta_{dia}']}
