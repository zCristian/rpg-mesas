"""Páginas da conta. Entrar, sair e os códigos por e-mail são do allauth (/contas/)."""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from cosmeticos.aparencia import vestir
from cosmeticos.etapas import o_que_falta

from .forms import PerfilForm


@login_required
def perfil(request):
    form = PerfilForm(request.POST or None, instance=request.user)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Perfil atualizado.')
        return redirect('contas:perfil')
    contexto = {'form': form}
    if settings.COSMETICOS:
        vestir([request.user])
        contexto['falta'] = o_que_falta(request.user.aparencia.mesas)
    return render(request, 'contas/perfil.html', contexto)


def privacidade(request):
    """Política de privacidade (o Google exige o link para publicar o login; a LGPD também pede)."""
    return render(request, 'contas/privacidade.html', _quem_responde())


def termos(request):
    """Termos de uso, aceitos ao entrar no site (o aviso é o componente c-aceite)."""
    return render(request, 'contas/termos.html', _quem_responde())


def _quem_responde():
    """Quem mantém o site e o e-mail de contato: ficam na hospedagem, não no código."""
    return {'responsavel': settings.NOME_DO_RESPONSAVEL, 'email_de_contato': settings.EMAIL_DE_CONTATO}
