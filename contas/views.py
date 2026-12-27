"""Páginas da conta. Entrar, sair e os códigos por e-mail são do allauth (/contas/)."""

import json

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from mesas.services import MESAS_DE_QUEM_E_NOVO

from . import avisos
from .forms import PerfilForm
from .models import Aparelho


@login_required
def perfil(request):
    form = PerfilForm(request.POST or None, instance=request.user)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Perfil atualizado.')
        return redirect('contas:perfil')
    return render(request, 'contas/perfil.html', {'form': form})


@require_POST
def ativar_avisos(request):
    """O static/js/avisos.js manda o registro que o navegador criou. Repetir só confirma que o aparelho existe."""
    if not request.user.is_authenticated:
        return HttpResponse(status=403)  # quem chama é um script: não adianta mandar para o login
    try:
        dados = json.loads(request.body)
        aparelho = avisos.registrar(request.user, dados['endpoint'], dados['keys']['p256dh'], dados['keys']['auth'])
    except (ValueError, KeyError, TypeError, ValidationError):
        return HttpResponse(status=400)
    request.session['aparelho'] = aparelho.pk  # para esquecer este aparelho ao sair da conta (sinais.py)
    return HttpResponse(status=204)


@require_POST
def desativar_avisos(request):
    if not request.user.is_authenticated:
        return HttpResponse(status=403)
    try:
        endereco = str(json.loads(request.body)['endpoint'])
    except (ValueError, KeyError, TypeError):
        return HttpResponse(status=400)
    Aparelho.objects.filter(usuario=request.user, endereco=endereco).delete()
    return HttpResponse(status=204)


def privacidade(request):
    """Política de privacidade (o Google exige o link para publicar o login; a LGPD também pede)."""
    return render(request, 'contas/privacidade.html', _quem_responde())


def termos(request):
    """Termos de uso, aceitos ao entrar no site (o aviso é o componente c-aceite)."""
    return render(request, 'contas/termos.html', _quem_responde() | {'mesas_de_quem_e_novo': MESAS_DE_QUEM_E_NOVO})


def _quem_responde():
    """Quem mantém o site e o e-mail de contato: ficam na hospedagem, não no código."""
    return {'responsavel': settings.NOME_DO_RESPONSAVEL, 'email_de_contato': settings.EMAIL_DE_CONTATO}
