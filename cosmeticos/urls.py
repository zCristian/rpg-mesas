from django.urls import path

from . import views

app_name = 'cosmeticos'

urlpatterns = [
    path('perfil/peca/', views.mudar_a_peca, name='peca'),
    path('perfil/peca/previa/', views.previa, name='previa'),
]
