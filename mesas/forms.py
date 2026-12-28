"""Formulário de criar mesa (decisões de 2026-12-22).

Dia numa lista dos próximos 30 dias, em dia/mês/ano ("Quinta, 24/12/2026"):
o calendário do navegador segue o idioma do aparelho e mostraria 12/24/2026
num navegador em inglês. Na tela, a lista vira o calendário do site
(static/js/calendario.js, 2026-12-28). Horário em passos de 30 min: assim ninguém marca
19h07. Duração em horas cheias, de 1h a 8h, porque a loja cobra por hora e meia
hora a mais pagaria uma inteira (2026-12-23). As
regras que olham as outras mesas (lugares da loja, conflito de horário, até
30 dias à frente) ficam no services.criar_mesa; este formulário só monta os
dados e mostra os erros no campo certo.
"""

from datetime import date, datetime, time, timedelta

from django import forms
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from config.palavras import sem_palavra_impropria
from contas.celular import CampoCelular

from . import acervo
from .formatos import data_completa, hora_do_relogio
from .formatos import duracao as formatar_duracao
from .models import Jogo, Loja, Mesa
from .services import ANTECEDENCIA_MAXIMA

# 8h às 23h30. A mesa pode passar da meia-noite (começa 22h, dura 4h: até 2h).
HORARIOS = [time(h, m) for h in range(8, 24) for m in (0, 30)]
DURACOES = range(60, 8 * 60 + 1, 60)  # em minutos: 1h, 2h, ..., 8h

# O título é o nome da mesa, não a descrição: o jogo e o nível têm campo próprio.
# Com 30, cabe em 2 linhas ao lado da peça de quem organiza, no celular
# (2026-12-24). Só para mesas novas: no banco o campo aceita 100, e as mesas que
# já existem com um título maior continuam valendo.
TITULO_MAXIMO = 30

# Recusas do services.criar_mesa que pertencem a um campo do formulário.
CAMPO_DA_RECUSA = {
    'no_passado': 'dia',
    'longe_demais': 'dia',
    'loja_cheia': 'horario',
    'conflito_de_horario': 'horario',
    'loja_fechada': 'horario',
    'sem_celular': 'celular',
}


def _rotulo_do_dia(dia, hoje):
    """"Hoje, 22/12/2026", "Amanhã, 23/12/2026", "Quinta, 24/12/2026"."""
    proximos = {hoje: 'Hoje', hoje + timedelta(days=1): 'Amanhã'}
    return f'{proximos[dia]}, {dia:%d/%m/%Y}' if dia in proximos else data_completa(dia)


class DeQuem(models.TextChoices):
    LOJA = 'loja', 'Da loja'
    EU = 'eu', 'Eu levo o jogo'


class MesaForm(forms.Form):
    """Numa loja com acervo, o jogo é escrito, com sugestões, e a pessoa diz de quem ele é.

    Sem acervo, é a lista do catálogo, como antes: a loja não disse o que tem.
    O celular só é pedido a quem ainda não deixou o seu (`usuario`).
    """

    loja = forms.ModelChoiceField(Loja.objects.order_by('nome'), empty_label=None)
    jogo = forms.ChoiceField(
        help_text='Não achou o jogo? Peça para a loja incluir.', error_messages={'required': 'Escolha o jogo.'},
    )
    titulo = forms.CharField(
        label='Título', max_length=TITULO_MAXIMO, validators=[sem_palavra_impropria],
        help_text=f'Até {TITULO_MAXIMO} caracteres.',
        error_messages={
            'required': 'Dê um título para a mesa.',
            'max_length': 'Use até %(limit_value)d caracteres (agora são %(show_value)d).',
        },
        widget=forms.TextInput(attrs={'placeholder': 'Ex.: A torre do mago'}),
    )
    dia = forms.TypedChoiceField(coerce=date.fromisoformat)  # opções no __init__: de hoje a 30 dias
    horario = forms.TypedChoiceField(
        label='Horário', coerce=time.fromisoformat, initial='19:00',
        choices=[(h.isoformat('minutes'), hora_do_relogio(h)) for h in HORARIOS],
    )
    duracao = forms.TypedChoiceField(
        label='Duração', coerce=int, initial=180,  # das 19h sugeridas às 22h, quando a loja fecha
        choices=[(minutos, formatar_duracao(timedelta(minutes=minutos))) for minutos in DURACOES],
    )
    vagas = forms.IntegerField(
        min_value=1, initial=4, help_text='Sem contar você.',
        error_messages=dict.fromkeys(('required', 'min_value'), 'A mesa precisa de pelo menos 1 vaga.'),
        widget=forms.NumberInput(attrs={'inputmode': 'numeric'}),
    )
    # As três opções à vista, uma peça cada: "Todos" no meio, e curto para caber no celular.
    nivel = forms.ChoiceField(
        label='Nível', initial=Mesa.Nivel.TODOS, widget=forms.RadioSelect,
        choices=[(nivel, 'Todos' if nivel == Mesa.Nivel.TODOS else nivel.label) for nivel in Mesa.Nivel],
    )
    descricao = forms.CharField(
        label='Descrição', required=False, validators=[sem_palavra_impropria],
        widget=forms.Textarea(attrs={'rows': 4, 'placeholder': 'O que vão jogar, se precisa trazer algo, se tem ficha pronta...'}),
    )

    celular = CampoCelular(
        label='Seu celular', help_text='A equipe da loja usa se precisar falar com você. Os jogadores não veem.',
        error_messages={'required': 'Escreva o seu celular.'},
    )

    def __init__(self, *args, agora=None, usuario=None, **kwargs):
        super().__init__(*args, **kwargs)
        if usuario is None or usuario.celular:  # sem usuário, é a estimativa: ela não precisa do número
            del self.fields['celular']
        hoje = timezone.localdate(agora or timezone.now())
        dias = (hoje + timedelta(days=n) for n in range(ANTECEDENCIA_MAXIMA.days + 1))
        self.fields['dia'].choices = [(dia.isoformat(), _rotulo_do_dia(dia, hoje)) for dia in dias]
        if loja := self._loja_com_acervo():
            self._escrever_o_jogo(loja)
            return
        # Jogos agrupados por tipo: RPG primeiro, depois tabuleiro.
        jogos = Jogo.objects.filter(sugerido=False).order_by('nome')
        self.fields['jogo'].choices = [('', 'Escolha o jogo')] + [
            (rotulo, [(str(jogo.pk), jogo.nome) for jogo in jogos if jogo.tipo == valor])
            for valor, rotulo in Jogo.Tipo.choices
        ]

    def _loja_com_acervo(self):
        valor = self['loja'].value()
        pk = getattr(valor, 'pk', valor)
        loja = Loja.objects.filter(pk=pk).first() if str(pk).isdigit() else None
        return loja if loja and loja.acervo.exists() else None

    def _escrever_o_jogo(self, loja):
        self.fields = {
            'loja': self.fields['loja'],
            'de_quem': forms.ChoiceField(label='De quem é o jogo?', choices=DeQuem, initial=DeQuem.LOJA, widget=forms.RadioSelect),
            'jogo': forms.CharField(
                max_length=acervo.NOME_MAXIMO, error_messages={'required': 'Escreva o nome do jogo.'},
                widget=forms.TextInput(attrs={'placeholder': 'Comece a escrever', 'autocomplete': 'off'}),
            ),
            # Só aparece com "Eu levo o jogo" (criar_mesa.css) e só vale para um nome que o site não conhece.
            'tipo': forms.ChoiceField(choices=Jogo.Tipo, initial=Jogo.Tipo.RPG, required=False, widget=forms.RadioSelect),
        } | {nome: campo for nome, campo in self.fields.items() if nome not in ('loja', 'jogo')}
        catalogo = Jogo.objects.filter(sugerido=False)
        na_estante = catalogo.filter(models.Q(nas_lojas__loja=loja, nas_lojas__na_estante=True) | models.Q(variados=True)).distinct()
        self.sugestoes = {DeQuem.LOJA: list(na_estante), DeQuem.EU: list(catalogo.filter(variados=False))}
        levo = self['de_quem'].value() == DeQuem.EU
        self.fields['jogo'].widget.attrs['list'] = f'jogos-{DeQuem.EU if levo else DeQuem.LOJA}'
        self.com_acervo = True

    com_acervo = False

    def clean_jogo(self):
        if not self.com_acervo:
            return Jogo.objects.get(pk=self.cleaned_data['jogo'])
        nome = ' '.join(self.cleaned_data['jogo'].split())
        if self.cleaned_data.get('de_quem') == DeQuem.EU:
            if jogo := acervo.jogo_do_catalogo(nome):
                return jogo
            sem_palavra_impropria(nome)
            # Ainda não grava: quem grava é o services.criar_mesa, junto com a mesa.
            return Jogo(nome=nome, tipo=self.data.get('tipo') if self.data.get('tipo') in Jogo.Tipo.values else Jogo.Tipo.RPG, sugerido=True)
        procurado = acervo.chave(nome)
        if jogo := next((j for j in self.sugestoes[DeQuem.LOJA] if acervo.chave(j.nome) == procurado), None):
            return jogo
        raise ValidationError(f'A loja não tem {nome} na estante. Escolha outro ou toque em "Eu levo o jogo".', code='fora_da_estante')

    def inicio_e_fim(self):
        """Início e fim no fuso da loja (America/Sao_Paulo), a partir de dia, horário e duração."""
        dados = self.cleaned_data
        inicio = timezone.make_aware(datetime.combine(dados['dia'], dados['horario']))
        return inicio, inicio + timedelta(minutes=dados['duracao'])

    def dados_da_mesa(self):
        """Os argumentos do services.criar_mesa (menos organizador e agora)."""
        dados = self.cleaned_data
        inicio, fim = self.inicio_e_fim()
        return {
            'loja': dados['loja'], 'jogo': dados['jogo'], 'titulo': dados['titulo'].strip(),
            'descricao': dados['descricao'].strip(), 'inicio': inicio, 'fim': fim,
            'vagas': dados['vagas'], 'nivel': dados['nivel'],
            'leva_o_jogo': dados.get('de_quem') == DeQuem.EU, 'celular': dados.get('celular', ''),
        }

    def mostrar_recusa(self, erro: ValidationError):
        """Põe o erro do services.criar_mesa no campo a que ele se refere."""
        if hasattr(erro, 'error_dict'):  # do full_clean da mesa: {'vagas': [...]}
            for campo, erros in erro.error_dict.items():
                for um in erros:
                    if um.code == 'vagas_demais':
                        um.params['quem'] = 'você'  # aqui, quem preenche é quem organiza
                self.add_error(campo if campo in self.fields else None, erros)
        else:
            self.add_error(CAMPO_DA_RECUSA.get(erro.code), erro)
