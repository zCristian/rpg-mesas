"""Ao sair da conta, o aparelho deixa de receber os avisos dela."""

from django.contrib.auth.signals import user_logged_out
from django.dispatch import receiver

from .models import Aparelho


@receiver(user_logged_out)
def esquecer_o_aparelho(request, user, **dados):
    # O sinal chega antes de a sessão ser apagada: ela ainda diz qual é este aparelho.
    aparelho = request.session.get('aparelho') if hasattr(request, 'session') else None
    if user and aparelho:
        Aparelho.objects.filter(pk=aparelho, usuario=user).delete()
