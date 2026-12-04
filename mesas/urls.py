from django.urls import path

from . import views

# Namespace: nos templates, use {% url 'mesas:home' %}.
app_name = 'mesas'

urlpatterns = [
    path('', views.home, name='home'),
]
