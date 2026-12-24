"""A tela "Sua peça". Com os cosméticos desligados, ela não existe (404)."""

from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache

from .forms import PecaForm
from .models import Escolha


def _so_ligado(view):
    @wraps(view)
    def conferir(request, *args, **kwargs):
        if not settings.COSMETICOS:
            raise Http404
        return view(request, *args, **kwargs)
    return conferir


def _formulario(request, dados=None):
    pessoa = request.user
    return PecaForm(dados, escolha=Escolha.objects.filter(pk=pessoa.pk).first(), letra=pessoa.inicial)


@_so_ligado
@login_required
@never_cache
def mudar_a_peca(request):
    form = _formulario(request, request.POST or None)
    if request.method == 'POST' and form.is_valid():
        form.salvar(request.user)
        messages.success(request, 'Peça atualizada.')
        return redirect('contas:perfil')
    return render(request, 'cosmeticos/peca.html', {'form': form})


@_so_ligado
@login_required
@never_cache
def previa(request):
    """Só a peça grande, com o que está marcado na tela. Não salva nada."""
    return render(request, 'cosmeticos/peca.html#previa', {'form': _formulario(request, request.GET)})
