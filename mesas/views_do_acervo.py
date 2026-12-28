"""O acervo da loja: as páginas de quem procura um jogo e as da equipe, que cuida dele. Regras em acervo.py."""

from urllib.parse import parse_qsl, urlencode, urlsplit

from django.contrib import messages
from django.db.models import Count, Q, Sum
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.cache import patch_vary_headers
from django.views.decorators.http import require_POST

from . import acervo, services
from .forms_do_acervo import BuscaForm, ColarForm, FichaForm, JogoNovoForm, PerguntasForm
from .models import Jogo, JogoDaLoja, Loja
from .views import _ir_para, pedido_parcial
from .views_da_loja import da_equipe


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


def _endereco(loja, filtros, **extra):
    """O endereço da lista com estes filtros: "/l/dalaran/jogos/?pessoas=4&tag=blefe"."""
    nomes = {'minutos': 'tempo', 'facil': 'comecando'}
    consulta = {nomes.get(nome, nome): 'sim' if nome == 'facil' else valor for nome, valor in filtros.items()} | extra
    url = reverse('mesas:jogos', args=[loja.slug])
    return f'{url}?{urlencode(consulta)}' if consulta else url


def _rotulo(nome, valor):
    match nome:
        case 'pessoas':
            return '1 pessoa' if valor == 1 else f'{valor} pessoas'
        case 'minutos':
            return f'Até {_horas(valor)}'
        case 'facil':
            return 'Fácil'
        case 'tag':
            return Jogo.Tag(valor).label
    return f'"{valor}"'


def _horas(minutos):
    horas = minutos // 60
    return f'{horas} hora' if horas == 1 else f'{horas} horas'


def jogos(request, slug):
    """A busca, as tags e a lista inteira numa página só (2026-12-28). As perguntas abrem por cima dela."""
    loja = _loja_com_acervo(slug)
    filtros = BuscaForm(request.GET).filtros()
    itens = acervo.na_estante(loja)
    if pedido_parcial(request) and 'contar' in request.GET:  # só o botão das perguntas: "Ver 11 jogos"
        resposta = render(request, 'mesas/jogos.html#contagem', {'loja': loja, 'quantos': len(acervo.filtrar(itens, **filtros))})
        patch_vary_headers(resposta, ['HX-Request'])
        return resposta

    def sem(nome):
        return {n: valor for n, valor in filtros.items() if n != nome}

    lista = acervo.procurar(loja, itens, **filtros)
    respostas = [nome for nome in ('pessoas', 'minutos', 'facil') if nome in filtros]
    # As perguntas abrem com o que está ligado; sem nenhuma resposta, com as sugeridas (4 pessoas, 2 horas, começando).
    iniciais = {'pessoas': filtros.get('pessoas', 4), 'tempo': str(filtros.get('minutos', '')),
                'comecando': 'sim' if 'facil' in filtros else 'nao'} if respostas else {}
    sugeridas = {nome: filtros[nome] for nome in ('busca', 'tag') if nome in filtros} | (
        {'pessoas': iniciais['pessoas'], 'minutos': filtros.get('minutos'), 'facil': 'facil' in filtros} if respostas
        else {'pessoas': 4, 'minutos': 120, 'facil': True})
    escolhida = filtros.get('tag', '')
    # Só as tags que algum jogo da estante tem. A escolhida vem primeiro: no celular, a fila desliza.
    usadas = {tag for item in itens for tag in item.jogo.tags} | {escolhida}
    tags = [{'valor': tag.value, 'rotulo': tag.label, 'ativa': tag == escolhida,
             'url': _endereco(loja, sem('tag') if tag == escolhida else sem('tag') | {'tag': tag.value})}
            for tag in sorted(Jogo.Tag, key=lambda tag: tag != escolhida) if tag in usadas]
    saidas = []
    if not lista:
        for nome, valor in filtros.items():
            if quantos := len(acervo.filtrar(itens, **sem(nome))):
                # Tirar a busca carrega a página: o campo dela fica fora do pedaço que o HTMX troca.
                saidas.append({'rotulo': _rotulo(nome, valor), 'url': _endereco(loja, sem(nome)), 'jogos': quantos, 'troca': nome != 'busca'})
    return _responder(request, 'mesas/jogos.html', 'jogos', {
        'loja': loja, 'jogos': lista, 'filtrada': bool(filtros), 'na_frente': len(acervo.mais_jogados(lista)),
        'busca': filtros.get('busca', ''), 'tag': escolhida, 'tags': tags, 'saidas': saidas,
        'respostas': [{'rotulo': _rotulo(nome, filtros[nome]), 'url': _endereco(loja, sem(nome))} for nome in respostas],
        'escondidos': [(nome, valor) for nome, valor in parse_qsl(urlsplit(_endereco(loja, sem('busca'))).query)],
        'perguntas': PerguntasForm(initial=iniciais), 'perguntas_abertas': 'perguntas' in request.GET,
        'quantos': len(acervo.filtrar(itens, **sugeridas)),
        'url_atual': _endereco(loja, filtros), 'url_das_perguntas': _endereco(loja, filtros, perguntas=1) + '#titulo-perguntas',
    })


def todos(request, slug):
    """A lista era uma página à parte até 2026-12-28: os links antigos continuam valendo, com os filtros."""
    antigos = {'hora': ('tempo', '60'), 'facil': ('comecando', 'sim')}
    consulta = dict(antigos.get(nome, (nome, valor)) for nome, valor in request.GET.items() if valor)
    url = reverse('mesas:jogos', args=[slug])
    return redirect(f'{url}?{urlencode(consulta)}' if consulta else url)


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
        acervo.completar(item.jogo, form.cleaned_data.get('descricao', ''), form.cleaned_data.get('tags', ()))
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
