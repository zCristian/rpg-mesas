from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Aparelho, User


@admin.register(User)
class UsuarioAdmin(UserAdmin):
    """O UserAdmin do Django já traz listas, filtros, busca e troca de senha."""

    fieldsets = [*UserAdmin.fieldsets, ('Avisos', {'fields': ['celular', 'celular_respondido']})]


@admin.register(Aparelho)
class AparelhoAdmin(admin.ModelAdmin):
    """Só para ver quem ativou os avisos: o registro nasce no navegador da pessoa. O endereço e as chaves não aparecem."""

    list_display = ['usuario', 'visto_em']
    fields = readonly_fields = ['usuario', 'visto_em']

    def has_add_permission(self, request):
        return False
