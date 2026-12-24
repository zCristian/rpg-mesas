from django.contrib import admin

from .models import Escolha


@admin.register(Escolha)
class EscolhaAdmin(admin.ModelAdmin):
    list_display = ['usuario', 'cor', 'padrao', 'moldura']
    list_filter = ['cor', 'padrao', 'moldura']
    search_fields = ['usuario__first_name', 'usuario__last_name', 'usuario__username']
    autocomplete_fields = ['usuario']
    list_select_related = ['usuario']
