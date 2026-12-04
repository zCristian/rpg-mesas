"""Admin do app mesas: a ferramenta da equipe da loja na demo.

Formulários de Loja e EventoLoja validam a capacidade (services.py): mudar
lugares ou cadastrar evento é operação normal da equipe. Mesas e inscrições
gravam direto, sem passar pelos serviços (o admin pode furar regras de
propósito, ex.: corrigir dados ou montar o seed_demo). Ver nota 10.
"""

from django import forms
from django.contrib import admin
from django.db.models import Count, Q

from . import services
from .models import EventoLoja, Inscricao, Jogo, Loja, LojaMembro, Mesa

admin.site.site_header = 'RPG Mesas — administração'
admin.site.site_title = 'RPG Mesas'
admin.site.index_title = 'Painel administrativo'


# --- Loja ---

class LojaAdminForm(forms.ModelForm):
    class Meta:
        model = Loja
        fields = '__all__'

    def clean_lugares(self):
        novos = self.cleaned_data['lugares']
        loja = self.instance  # ainda com o valor antigo (só muda depois do clean)
        # Só reduzir pode estourar a capacidade; aumentar sempre cabe.
        # (No M3, aumentar também promove a lista de espera.)
        if loja.pk and novos < loja.lugares:
            services.validar_lugares_da_loja(loja, novos)
        return novos


class LojaMembroInline(admin.TabularInline):
    model = LojaMembro
    extra = 0
    autocomplete_fields = ['usuario']


@admin.register(Loja)
class LojaAdmin(admin.ModelAdmin):
    form = LojaAdminForm
    list_display = ['nome', 'cidade', 'lugares', 'modelo_cobranca']
    list_filter = ['cidade', 'modelo_cobranca']
    search_fields = ['nome', 'cidade']
    prepopulated_fields = {'slug': ['nome']}
    fieldsets = [
        (None, {'fields': ['nome', 'slug', 'endereco', 'cidade', 'instagram']}),
        ('Capacidade e cobrança', {
            'fields': ['lugares', 'modelo_cobranca', 'preco_hora', 'preco_entrada'],
        }),
    ]
    inlines = [LojaMembroInline]


# --- Jogo ---

@admin.register(Jogo)
class JogoAdmin(admin.ModelAdmin):
    list_display = ['nome', 'tipo']
    list_filter = ['tipo']
    search_fields = ['nome']
    prepopulated_fields = {'slug': ['nome']}


# --- Mesa e inscrições ---

class InscricaoInline(admin.TabularInline):
    model = Inscricao
    extra = 0
    fields = ['usuario', 'status', 'entrou_em', 'checkin_em']
    autocomplete_fields = ['usuario']


@admin.register(Mesa)
class MesaAdmin(admin.ModelAdmin):
    list_display = ['titulo', 'loja', 'jogo', 'inicio', 'fim', 'organizador', 'confirmados_e_vagas', 'status']
    list_filter = ['status', 'loja', 'jogo__tipo', 'nivel']
    search_fields = ['titulo', 'jogo__nome', 'organizador__username', 'organizador__first_name']
    date_hierarchy = 'inicio'
    autocomplete_fields = ['jogo', 'organizador']
    list_select_related = ['loja', 'jogo', 'organizador']
    readonly_fields = ['checkin_token', 'criado_em']
    fieldsets = [
        (None, {'fields': ['loja', 'jogo', 'organizador', 'titulo', 'descricao', 'nivel']}),
        ('Horário e vagas', {'fields': ['inicio', 'fim', 'vagas', 'status']}),
        ('Check-in', {'fields': ['checkin_token', 'criado_em'], 'classes': ['collapse']}),
    ]
    inlines = [InscricaoInline]

    def get_queryset(self, request):
        # Conta os confirmados na mesma consulta da lista (senão: uma por linha).
        return super().get_queryset(request).annotate(
            n_confirmados=Count('inscricoes', filter=Q(inscricoes__status=Inscricao.Status.CONFIRMADO))
        )

    @admin.display(description='confirmados', ordering='n_confirmados')
    def confirmados_e_vagas(self, mesa):
        return f'{mesa.n_confirmados}/{mesa.vagas}'


@admin.register(Inscricao)
class InscricaoAdmin(admin.ModelAdmin):
    list_display = ['usuario', 'mesa', 'status', 'entrou_em', 'checkin_em']
    list_filter = ['status', 'mesa__loja']
    search_fields = ['usuario__username', 'usuario__first_name', 'mesa__titulo']
    autocomplete_fields = ['mesa', 'usuario']
    list_select_related = ['usuario', 'mesa']


# --- Evento da loja ---

class EventoLojaAdminForm(forms.ModelForm):
    class Meta:
        model = EventoLoja
        fields = '__all__'

    def clean(self):
        dados = super().clean()
        loja, inicio, fim, lugares = (dados.get(c) for c in ('loja', 'inicio', 'fim', 'lugares'))
        # Só valida a capacidade se o resto estiver certo; os outros erros
        # (fim antes do início, mais lugares que a loja) já têm mensagem própria.
        if loja and inicio and fim and lugares is not None and fim > inicio and lugares <= loja.lugares:
            services.validar_evento(loja, inicio, fim, lugares, evento=self.instance)
        return dados


@admin.register(EventoLoja)
class EventoLojaAdmin(admin.ModelAdmin):
    form = EventoLojaAdminForm
    list_display = ['titulo', 'loja', 'inicio', 'fim', 'lugares']
    list_filter = ['loja']
    search_fields = ['titulo']
    date_hierarchy = 'inicio'
