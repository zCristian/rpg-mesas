from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class UsuarioAdmin(UserAdmin):
    """O UserAdmin do Django já traz listas, filtros, busca e troca de senha."""

    fieldsets = [*UserAdmin.fieldsets, ('Avisos', {'fields': ['celular', 'celular_respondido']})]
