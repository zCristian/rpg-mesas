"""Variáveis que todos os templates recebem (TEMPLATES → context_processors)."""

from django.conf import settings


def login(request):
    """Quais formas de login estão ligadas: a tela de entrar mostra só essas."""
    return {
        'login_com_google': settings.LOGIN_COM_GOOGLE,
        'login_por_email': settings.LOGIN_POR_EMAIL,
    }
