"""Rotas do projeto. Cada app define as suas em <app>/urls.py.

https://docs.djangoproject.com/en/6.1/topics/http/urls/
"""
from django.contrib import admin
from django.urls import include, path

from . import pwa

urlpatterns = [
    path('admin/', admin.site.urls),
    path('manifest.webmanifest', pwa.manifesto, name='manifesto'),
    path('sw.js', pwa.service_worker, name='service_worker'),
    path('contas/', include('allauth.urls')),  # entrar, sair, código por e-mail, Google
    path('', include('contas.urls')),
    path('', include('cosmeticos.urls')),  # a peça da pessoa; 404 com COSMETICOS desligado
    path('', include('mesas.urls')),
]
