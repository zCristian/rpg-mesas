from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User

# O UserAdmin do Django já traz listas, filtros, busca e troca de senha.
admin.site.register(User, UserAdmin)
