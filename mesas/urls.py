from django.urls import path

from . import views

# Namespace: nos templates, use {% url 'mesas:home' %}.
app_name = 'mesas'

urlpatterns = [
    path('', views.home, name='home'),
    path('l/<slug:slug>/', views.loja, name='loja'),
    path('l/<slug:slug>/painel/', views.painel, name='painel'),
    path('m/<int:pk>/', views.mesa, name='mesa'),
    path('m/<int:pk>/entrar/', views.entrar, name='entrar'),
    path('m/<int:pk>/sair/', views.sair, name='sair'),
    path('m/<int:pk>/cancelar/', views.cancelar, name='cancelar'),
    # O token (letras, números, - e _) vai no QR code da mesa.
    path('m/<int:pk>/checkin/<slug:token>/', views.checkin, name='checkin'),
    path('m/<int:pk>/qr/', views.qr_da_mesa, name='qr_da_mesa'),
    path('m/<int:pk>/qr/presenca/', views.presenca_da_mesa, name='presenca_da_mesa'),
    path('minhas-mesas/', views.minhas_mesas, name='minhas_mesas'),
    path('criar-mesa/', views.criar_mesa, name='criar_mesa'),
    path('criar-mesa/estimativa/', views.estimativa_da_mesa, name='estimativa_da_mesa'),
    # Catálogo dos componentes de template, só para a equipe do site (is_staff).
    path('componentes/', views.componentes, name='componentes'),
]
