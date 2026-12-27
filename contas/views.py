"""Páginas da conta. Entrar, sair e os códigos por e-mail são do allauth (/contas/)."""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from mesas.services import MESAS_DE_QUEM_E_NOVO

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
    return render(request, 'contas/privacidade.html', _quem_responde())


def termos(request):
    """Termos de uso, aceitos ao entrar no site (o aviso é o componente c-aceite)."""
    return render(request, 'contas/termos.html', _quem_responde() | {'mesas_de_quem_e_novo': MESAS_DE_QUEM_E_NOVO})


def _quem_responde():
    """Quem mantém o site e o e-mail de contato: ficam na hospedagem, não no código."""
    return {'responsavel': settings.NOME_DO_RESPONSAVEL, 'email_de_contato': settings.EMAIL_DE_CONTATO}
