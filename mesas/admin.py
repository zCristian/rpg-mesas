"""Admin do app mesas: a ferramenta da equipe da loja na demo.

Formulários de Loja e EventoLoja validam a capacidade (services.py): mudar
lugares ou cadastrar evento é operação normal da equipe. Mesas e inscrições
gravam direto, sem passar pelos serviços (o admin pode furar regras de
propósito, ex.: corrigir dados ou montar o seed_demo). Ver nota 10.
"""

from io import StringIO

from django import forms
from django.contrib import admin, messages
from django.core.management import CommandError, call_command
from django.utils import timezone

from . import services
from .management.commands.seed_demo import LOJA as LOJA_DA_DEMO
from .forms_do_acervo import TagsField
from .models import DataDiferente, EventoLoja, HorarioDaSemana, Inscricao, Jogo, JogoDaLoja, Loja, LojaMembro, Mesa

admin.site.site_header = 'Vai Rolar — administração'
admin.site.site_title = 'Vai Rolar'
admin.site.index_title = 'Painel administrativo'


# --- Loja ---

class LojaAdminForm(forms.ModelForm):
    class Meta:
        model = Loja
        fields = '__all__'

    def clean_lugares(self):
        novos = self.cleaned_data['lugares']
        loja = self.instance  # ainda com o valor antigo (só muda depois do clean)
        # Só reduzir pode estourar a capacidade; aumentar sempre cabe
        # (e promove a lista de espera: LojaAdmin.save_model).
        if loja.pk and novos < loja.lugares:
            services.validar_lugares_da_loja(loja, novos)
        return novos


class LojaMembroInline(admin.TabularInline):
    model = LojaMembro
    extra = 0
    autocomplete_fields = ['usuario']


class HorarioDaSemanaInline(admin.TabularInline):
    model = HorarioDaSemana
    extra = 0
    max_num = 7


class DataDiferenteInline(admin.TabularInline):
    """Só para ver: mudar uma data cancela mesas, e isso é da área da loja (services.mudar_data)."""

    model = DataDiferente
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Loja)
class LojaAdmin(admin.ModelAdmin):
    form = LojaAdminForm
    list_display = ['nome', 'cidade', 'lugares', 'modelo_cobranca', 'demonstracao']
    list_filter = ['cidade', 'modelo_cobranca', 'demonstracao']
    search_fields = ['nome', 'cidade']
    prepopulated_fields = {'slug': ['nome']}
    readonly_fields = ['demo_renovada_em']
    fieldsets = [
        (None, {'fields': ['nome', 'slug', 'endereco', 'cidade', 'instagram', 'demonstracao', 'demo_renovada_em']}),
        ('Capacidade e cobrança', {
            'fields': ['lugares', 'modelo_cobranca', 'preco_hora', 'preco_entrada'],
        }),
    ]
    inlines = [LojaMembroInline, HorarioDaSemanaInline, DataDiferenteInline]
    actions = ['recriar_agenda_da_demo']

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if change and 'lugares' in form.changed_data and obj.lugares > form.initial['lugares']:
            avisar_promovidas(request, self, services.liberar_lugares(obj, timezone.now()))

    @admin.action(description='Refazer as mesas de exemplo e apagar as de teste', permissions=['change'])
    def recriar_agenda_da_demo(self, request, queryset):
        """O mesmo que `seed_demo --recriar`, sem terminal (decisão de 2026-12-22).

        As datas se renovam sozinhas, todo dia (demo.py). Esta ação é para antes de uma
        apresentação: apaga também o que alguém criou testando, que a renovação deixa ficar.
        Só serve para a loja do seed_demo: em qualquer outra, recusa sem mexer em nada.
        """
        lojas = list(queryset)
        if len(lojas) != 1 or lojas[0].slug != LOJA_DA_DEMO['slug'] or not lojas[0].demonstracao:
            self.message_user(
                request,
                f'Selecione só a loja de demonstração ({LOJA_DA_DEMO["nome"]}). Nenhuma loja foi alterada.',
                messages.ERROR,
            )
            return
        saida = StringIO()
        try:
            call_command('seed_demo', '--recriar', stdout=saida)
        except CommandError as erro:
            self.message_user(request, f'As mesas de exemplo não foram refeitas: {erro}', messages.ERROR)
            return
        # Do resumo do comando, a linha da mesa da história (dia e vagas).
        historia = next((linha.strip() for linha in saida.getvalue().splitlines() if 'Mesa da história' in linha), '')
        self.message_user(request, f'As mesas de exemplo foram refeitas a partir de hoje, e as de teste, apagadas. {historia}', messages.SUCCESS)


# --- Jogo ---

class JogoAdminForm(forms.ModelForm):
    tags = TagsField(label='Tags')

    class Meta:
        model = Jogo
        fields = '__all__'


@admin.register(Jogo)
class JogoAdmin(admin.ModelAdmin):
    form = JogoAdminForm
    list_display = ['nome', 'tipo', 'descricao', 'estilo', 'variados']
    list_filter = ['tipo', 'variados', ('descricao', admin.EmptyFieldListFilter)]
    search_fields = ['nome']
    prepopulated_fields = {'slug': ['nome']}

    @admin.display(description='tags')
    def estilo(self, jogo):
        return ', '.join(jogo.nomes_das_tags)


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
        ('Horário e vagas', {'fields': ['inicio', 'fim', 'vagas', 'status', 'cancelada_pela_loja', 'motivo_do_cancelamento']}),
        ('Check-in', {'fields': ['checkin_token', 'criado_em'], 'classes': ['collapse']}),
    ]
    inlines = [InscricaoInline]

    def get_queryset(self, request):
        # Conta os confirmados na mesma consulta da lista (senão: uma por linha).
        return super().get_queryset(request).com_contagens()

    @admin.display(description='confirmados', ordering='n_confirmados')
    def confirmados_e_vagas(self, mesa):
        return f'{mesa.n_confirmados}/{mesa.vagas}'


@admin.register(Inscricao)
class InscricaoAdmin(admin.ModelAdmin):
    list_display = ['usuario', 'mesa', 'status', 'entrou_em', 'checkin_em', 'origem']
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

    # Evento com menos lugares, em outro horário ou apagado devolve lugares à
    # loja: a lista de espera sobe. Conferir o horário antigo e o novo basta.
    def save_model(self, request, obj, form, change):
        antes = (form.initial.get('inicio'), form.initial.get('fim')) if change else (None, None)
        super().save_model(request, obj, form, change)
        if change:
            inicio, fim = min(antes[0], obj.inicio), max(antes[1], obj.fim)
            avisar_promovidas(request, self, services.liberar_lugares(obj.loja, inicio, fim))

    def delete_model(self, request, obj):
        super().delete_model(request, obj)
        avisar_promovidas(request, self, services.liberar_lugares(obj.loja, obj.inicio, obj.fim))

    def delete_queryset(self, request, queryset):
        eventos = list(queryset)
        super().delete_queryset(request, queryset)
        for evento in eventos:
            avisar_promovidas(request, self, services.liberar_lugares(evento.loja, evento.inicio, evento.fim))


def avisar_promovidas(request, model_admin, promovidas):
    if promovidas:
        nomes = ', '.join(f'{i.usuario.nome_publico} ({i.mesa})' for i in promovidas)
        model_admin.message_user(request, f'Saíram da lista de espera e entraram na mesa: {nomes}.', messages.SUCCESS)


@admin.register(JogoDaLoja)
class JogoDaLojaAdmin(admin.ModelAdmin):
    list_display = ['jogo', 'loja', 'copias', 'na_estante', 'pessoas_de', 'pessoas_ate', 'minutos', 'dificuldade']
    list_filter = ['loja', 'na_estante', 'dificuldade']
    list_select_related = ['jogo', 'loja']
    search_fields = ['jogo__nome']
