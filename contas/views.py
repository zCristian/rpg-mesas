"""Páginas da conta. Entrar, sair e os códigos por e-mail são do allauth (/contas/)."""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from .forms import PerfilForm


@login_required
def perfil(request):
    form = PerfilForm(request.POST or None, instance=request.user)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Perfil atualizado.')
        return redirect('contas:perfil')
    return render(request, 'contas/perfil.html', {'form': form})


def privacidade(request):
    """Política de privacidade (o Google exige o link para publicar o login; a LGPD também pede)."""
    return render(request, 'contas/privacidade.html', {'email_de_contato': settings.EMAIL_DE_CONTATO})
