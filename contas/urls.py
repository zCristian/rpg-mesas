from django.urls import path

from . import views

app_name = 'contas'

urlpatterns = [
    path('perfil/', views.perfil, name='perfil'),
    path('privacidade/', views.privacidade, name='privacidade'),
    path('termos/', views.termos, name='termos'),
]
