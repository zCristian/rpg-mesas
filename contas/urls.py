from django.urls import path

from . import views

app_name = 'contas'

urlpatterns = [
    path('perfil/', views.perfil, name='perfil'),
    path('avisos/ativar/', views.ativar_avisos, name='ativar_avisos'),
    path('avisos/desativar/', views.desativar_avisos, name='desativar_avisos'),
    path('privacidade/', views.privacidade, name='privacidade'),
    path('termos/', views.termos, name='termos'),
]
