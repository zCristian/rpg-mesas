"""Páginas da conta. Entrar, sair e os códigos por e-mail são do allauth (/contas/)."""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from cosmeticos.aparencia import vestir
from cosmeticos.forms import PecaForm

from .forms import PerfilForm


@login_required
def perfil(request):
    form = PerfilForm(request.POST or None, instance=request.user)
    peca = None  # a cor da peça, só com os cosméticos ligados
    if settings.COSMETICOS:
        vestir([request.user])
        peca = PecaForm(request.POST or None, atual=request.user.aparencia.cor)
    if request.method == 'POST' and form.is_valid() and (peca is None or peca.is_valid()):
        form.save()
        if peca:
            peca.salvar(request.user)
        messages.success(request, 'Perfil atualizado.')
        return redirect('contas:perfil')
    return render(request, 'contas/perfil.html', {'form': form, 'peca': peca})


def privacidade(request):
    """Política de privacidade (o Google exige o link para publicar o login; a LGPD também pede)."""
    return render(request, 'contas/privacidade.html', _quem_responde())


def termos(request):
    """Termos de uso, aceitos ao entrar no site (o aviso é o componente c-aceite)."""
    return render(request, 'contas/termos.html', _quem_responde())


def _quem_responde():
    """Quem mantém o site e o e-mail de contato: ficam na hospedagem, não no código."""
    return {'responsavel': settings.NOME_DO_RESPONSAVEL, 'email_de_contato': settings.EMAIL_DE_CONTATO,
            'cosmeticos': settings.COSMETICOS}  # a política só fala da peça quando ela existe
