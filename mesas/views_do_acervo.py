"""O acervo da loja: as páginas de quem procura um jogo e as da equipe, que cuida dele. Regras em acervo.py."""

from django.contrib import messages
from django.db.models import Count, Q, Sum
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.cache import patch_vary_headers
from django.views.decorators.http import require_POST

from . import acervo, services
from .forms_do_acervo import BuscaForm, ColarForm, FichaForm, JogoNovoForm, PerguntasForm
from .models import JogoDaLoja, Loja
from .views import _ir_para, pedido_parcial
from .views_da_loja import da_equipe

POUCOS = 10  # quantos jogos a página das perguntas mostra antes de "Ver mais"


def _loja_com_acervo(slug):
    loja = get_object_or_404(Loja, slug=slug)
    if not loja.acervo.exists():
        raise Http404('Esta loja não publicou os jogos.')
    return loja


def _responder(request, template, pedaco, contexto):
    """A página inteira ou, ao HTMX, só o pedaço que muda."""
    resposta = render(request, f'{template}#{pedaco}' if pedido_parcial(request) else template, contexto)
    patch_vary_headers(resposta, ['HX-Request'])
    return resposta


def perguntas(request, slug):
    """"O que dá para jogar?": três perguntas e só os jogos que servem.

    Primeiro os que já têm mesa marcada, depois os mais jogados.
    """
    loja = _loja_com_acervo(slug)
    form = PerguntasForm(request.GET if 'pessoas' in request.GET else None)
    jogos = sorted(acervo.procurar(loja, **form.filtros()), key=lambda jogo: (not jogo.mesa, -jogo.vezes))
    mais = 'mais' in request.GET or len(jogos) == POUCOS + 1  # não esconde um jogo só
    consulta = request.GET.copy()
    consulta['mais'] = '1'
    return _responder(request, 'mesas/jogos.html', 'resultado', {
        'loja': loja, 'form': form, 'total': len(jogos), 'jogos': jogos if mais else jogos[:POUCOS],
        'faltam': 0 if mais else max(len(jogos) - POUCOS, 0), 'consulta': consulta.urlencode(),
    })


def todos(request, slug):
    loja = _loja_com_acervo(slug)
    form = BuscaForm(request.GET or None)
    filtros = form.filtros()
    jogos = acervo.procurar(loja, **filtros)
    return _responder(request, 'mesas/jogos_todos.html', 'resultado', {
        'loja': loja, 'form': form, 'jogos': jogos,
        'mais_jogados': [] if any(filtros.values()) else acervo.mais_jogados(jogos),  # com filtro, só o que a pessoa pediu
    })


def jogo(request, slug, jogo):
    item = get_object_or_404(JogoDaLoja.objects.select_related('loja', 'jogo'), loja__slug=slug, jogo__slug=jogo)
    mesas = [(mesa, services.estado_da_mesa(mesa)) for mesa in acervo.mesas_do_jogo(item.loja, item.jogo)[:10]]
    return render(request, 'mesas/jogo.html',
                  {'loja': item.loja, 'item': item, 'pessoas': acervo.pessoas_do_jogo(item), 'mesas': mesas,
                   'vezes': acervo.vezes_jogado(item.loja).get(item.jogo_id, 0)})


# --- Só a equipe ---

def _resumo(loja):
    return loja.acervo.aggregate(
        jogos=Count('pk', filter=Q(na_estante=True)), copias=Sum('copias', filter=Q(na_estante=True), default=0),
        sem_ficha=Count('pk', filter=Q(pessoas_ate=None) | Q(minutos=None) | Q(dificuldade='')),
    )


@da_equipe
def cuidar(request, loja):
    itens = list(loja.acervo.select_related('jogo'))
    if busca := request.GET.get('busca', '').strip():
        itens = [item for item in itens if acervo.chave(busca) in acervo.chave(item.jogo.nome)]
    itens.sort(key=lambda item: acervo.chave(item.jogo.nome))
    return _responder(request, 'mesas/acervo.html', 'lista',
                      {'loja': loja, 'itens': itens, 'busca': busca, 'resumo': _resumo(loja)})


@da_equipe
@require_POST
def mudar(request, loja, pk):
    """Uma cópia a mais ou a menos, tirar da estante por enquanto ou pôr de volta."""
    item = get_object_or_404(loja.acervo.select_related('jogo'), pk=pk)
    match request.POST.get('acao'):
        case 'mais':
            item.copias = min(item.copias + 1, 99)
        case 'menos':
            item.copias = max(item.copias - 1, 1)
        case 'tirar':
            item.na_estante = False
        case 'voltar':
            item.na_estante = True
    item.save(update_fields=['copias', 'na_estante'])
    if not pedido_parcial(request):
        return redirect('mesas:acervo', loja.slug)
    return render(request, 'mesas/acervo.html#linha', {'loja': loja, 'item': item, 'resumo': _resumo(loja), 'mudou': True})


@da_equipe
def adicionar(request, loja):
    form = JogoNovoForm(request.POST or None, instance=JogoDaLoja(loja=loja))
    if request.method == 'POST' and form.is_valid():
        item = acervo.por_no_acervo(loja, **form.cleaned_data)
        messages.success(request, f'{item.jogo.nome} está no acervo.')
        return redirect('mesas:acervo', loja.slug)
    return render(request, 'mesas/acervo_jogo.html', {'loja': loja, 'form': form})


@da_equipe
def editar(request, loja, pk):
    item = get_object_or_404(loja.acervo.select_related('jogo'), pk=pk)
    if request.method == 'POST' and request.POST.get('acao') == 'apagar':
        item.delete()  # só do acervo: as mesas guardam o Jogo
        messages.success(request, f'{item.jogo.nome} saiu do acervo.')
        return _ir_para(request, reverse('mesas:acervo', args=[loja.slug]))
    form = FichaForm(request.POST or None, instance=item)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, f'{item.jogo.nome} atualizado.')
        return redirect('mesas:acervo', loja.slug)
    return render(request, 'mesas/acervo_jogo.html', {'loja': loja, 'form': form, 'item': item})


@da_equipe
def colar(request, loja):
    """Primeiro mostra o que entendeu da lista; só grava no segundo toque."""
    form = ColarForm(request.POST or None)
    linhas = []
    if request.method == 'POST' and form.is_valid():
        linhas = acervo.ler_lista(loja, form.cleaned_data['lista'])
        if request.POST.get('acao') == 'adicionar':
            for linha in linhas:
                acervo.por_no_acervo(loja, linha.nome, linha.copias)
            messages.success(request, '1 jogo no acervo.' if len(linhas) == 1 else f'{len(linhas)} jogos no acervo.')
            return redirect('mesas:acervo', loja.slug)
    return render(request, 'mesas/acervo_colar.html', {
        'loja': loja, 'form': form, 'linhas': linhas, 'novos': sum(linha.item is None for linha in linhas)})
