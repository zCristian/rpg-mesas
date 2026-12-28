"""Variáveis que todos os templates recebem (TEMPLATES → context_processors)."""

from django.conf import settings

from .avisos import chave_publica


def login(request):
    """Quais formas de login estão ligadas (a tela de entrar mostra só essas) e a chave dos avisos."""
    return {
        'login_com_google': settings.LOGIN_COM_GOOGLE,
        'login_por_email': settings.LOGIN_POR_EMAIL,
        'avisos_pelo_relogio': settings.AVISOS_PELO_RELOGIO,  # só promete o lembrete onde ele sai
        'chave_dos_avisos': chave_publica(),  # calculada uma vez só
    }
