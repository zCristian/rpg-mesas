"""O que o site muda no login do allauth (ACCOUNT_ADAPTER)."""

from allauth.account.adapter import DefaultAccountAdapter
from allauth.account.utils import get_login_redirect_url


class Adaptador(DefaultAccountAdapter):
    def post_login(self, request, user, *, redirect_url, **dados):
        """Guarda para onde a pessoa volta: a mensagem de boas-vindas
        (templates/account/messages/logged_in.txt) muda se for uma mesa."""
        request.destino_do_login = get_login_redirect_url(request, redirect_url)
        return super().post_login(request, user, redirect_url=redirect_url, **dados)
