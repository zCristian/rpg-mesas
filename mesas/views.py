"""Páginas da loja e da mesa, e as ações de entrar, sair e cancelar.

Views finas: buscam os objetos, pedem as regras ao services.py e os textos ao
compartilhar.py, e renderizam. As páginas são abertas; só as ações pedem login.
"""

from urllib.parse import urlencode

from django.contrib import messages
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.cache import patch_vary_headers
from django.views.decorators.http import require_POST

from . import compartilhar, services
from .models import Inscricao, Jogo, Loja, Mesa


def home(request):
    """Lista de lojas (decisão de 2026-12-22: lista, e não redirecionar para a demo)."""
    lojas = Loja.objects.annotate(
        mesas_marcadas=Count('mesas', filter=Q(mesas__status=Mesa.Status.ABERTA, mesas__fim__gt=timezone.now())),
    )
    return render(request, 'mesas/home.html', {'lojas': lojas})


def loja(request, slug):
    """Agenda da loja. Com HTMX (o filtro RPG/tabuleiro), devolve só a agenda."""
    loja = get_object_or_404(Loja, slug=slug)
    tipo = request.GET.get('tipo')
    if tipo not in Jogo.Tipo.values:
        tipo = None  # ?tipo= vazio ou inventado: mostra tudo
    agora = timezone.now()
    agenda = services.agenda_da_loja(loja, tipo=tipo, agora=agora)

    url_da_loja = loja.get_absolute_url()
    contexto = {
        'loja': loja,
        'agenda': agenda,
        'hoje': timezone.localdate(agora),
        'tipo_rotulo': Jogo.Tipo(tipo).label if tipo else '',
        'filtros': [
            {'rotulo': rotulo, 'url': f'{url_da_loja}?tipo={valor}' if valor else url_da_loja, 'ativo': valor == tipo}
            for valor, rotulo in [(None, 'Tudo'), *Jogo.Tipo.choices]
        ],
    }

    if pedido_parcial(request):
        resposta = render(request, 'mesas/_agenda.html', contexto)
    else:
        url = request.build_absolute_uri(url_da_loja)
        n_mesas = sum(1 for dia in agenda for item in dia.itens if item.mesa)
        contexto |= {
            'link_whatsapp': compartilhar.link_whatsapp(compartilhar.texto_da_loja(loja, url)),
            'previa': {
                'titulo': f'{loja.nome} · agenda de mesas',
                'descricao': compartilhar.previa_da_loja(loja, n_mesas),
                'url': url,
            },
        }
        resposta = render(request, 'mesas/loja.html', contexto)

    # A mesma URL responde a página inteira ou só a agenda, conforme o
    # cabeçalho HX-Request: o cache do navegador precisa separar as duas.
    patch_vary_headers(resposta, ['HX-Request'])
    return resposta


def mesa(request, pk):
    """Página da mesa. Abre mesmo cancelada ou encerrada: o link pode ter circulado."""
    return render(request, 'mesas/mesa.html', _contexto_da_mesa(request, pk))


@require_POST
def entrar(request, pk):
    """Entra na mesa (ou na lista de espera). Com HTMX, devolve só o miolo da página."""
    return _participar(request, pk, services.entrar_na_mesa)


@require_POST
def sair(request, pk):
    """Sai da mesa ou da lista de espera."""
    return _participar(request, pk, services.sair_da_mesa)


@require_POST
def cancelar(request, pk):
    """Quem organiza cancela a mesa. Muda a página toda, então recarrega em vez de trocar um pedaço."""
    mesa = get_object_or_404(Mesa, pk=pk)
    if not request.user.is_authenticated:
        return _ir_para(request, _url_de_entrar(mesa))
    try:
        services.cancelar_mesa(mesa, request.user)
    except services.OperacaoRecusada as recusa:
        messages.error(request, ' '.join(recusa.messages))
    else:
        messages.success(request, 'Mesa cancelada. Avise quem estava inscrito: a página da mesa já mostra o aviso.')
    return _ir_para(request, mesa.get_absolute_url())


def _participar(request, pk, operacao):
    mesa = get_object_or_404(Mesa, pk=pk)
    if not request.user.is_authenticated:
        # O botão só aparece para quem entrou no site; aqui chega quem teve a sessão vencida.
        return _ir_para(request, _url_de_entrar(mesa))
    erro = ''
    try:
        operacao(mesa, request.user)
    except services.OperacaoRecusada as recusa:
        erro = ' '.join(recusa.messages)

    if not pedido_parcial(request):  # sem JavaScript: formulário comum
        if erro:
            messages.error(request, erro)
        return redirect(mesa)
    # O texto do lugar da pessoa ("Você está na mesa!") já confirma o que aconteceu;
    # só a recusa precisa de mensagem.
    resposta = render(request, 'mesas/_mesa_corpo.html', _contexto_da_mesa(request, pk) | {'erro': erro})
    patch_vary_headers(resposta, ['HX-Request'])
    return resposta


def _contexto_da_mesa(request, pk):
    """Tudo que a página da mesa (e o miolo que o HTMX troca) mostra."""
    mesa = get_object_or_404(
        Mesa.objects.select_related('loja', 'jogo', 'organizador').com_contagens(), pk=pk,
    )
    agora = timezone.now()
    estado = services.estado_da_mesa(mesa, agora=agora)
    jogadores = [
        inscricao.usuario
        for inscricao in mesa.inscricoes.filter(status=Inscricao.Status.CONFIRMADO)
        .select_related('usuario').order_by('entrou_em')
    ]
    url = request.build_absolute_uri(mesa.get_absolute_url())
    return {
        'mesa': mesa,
        'estado': estado,
        'participacao': services.participacao_na_mesa(mesa, request.user, estado, agora=agora),
        'jogadores': jogadores,
        'url_de_entrar': _url_de_entrar(mesa),
        'link_whatsapp': compartilhar.link_whatsapp(compartilhar.texto_da_mesa(mesa, estado, url)),
        'previa': {
            'titulo': mesa.titulo,
            'descricao': compartilhar.previa_da_mesa(mesa, estado),
            'url': url,
        },
    }


def _url_de_entrar(mesa):
    """Tela de entrar no site, voltando para a mesa depois (sem entrar nela sozinho)."""
    return f"{reverse('account_login')}?{urlencode({'next': mesa.get_absolute_url()})}"


def _ir_para(request, url):
    """Redireciona. Ao HTMX, pede a troca da página inteira (HX-Redirect), e não de um pedaço."""
    if request.headers.get('HX-Request') == 'true':
        resposta = HttpResponse()
        resposta['HX-Redirect'] = url
        return resposta
    return redirect(url)


def pedido_parcial(request):
    """O HTMX pediu só um pedaço da página?

    Exceção: ao voltar no navegador para uma página que não está no cache do
    HTMX, ele pede a página de novo (HX-History-Restore-Request) e precisa
    dela inteira, senão a tela fica só com o pedaço.
    """
    return (
        request.headers.get('HX-Request') == 'true'
        and request.headers.get('HX-History-Restore-Request') != 'true'
    )
