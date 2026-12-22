"""Páginas públicas: lista de lojas, agenda da loja e página da mesa.

Views finas: buscam os objetos, pedem as regras ao services.py e os textos ao
compartilhar.py, e renderizam. Nenhuma página pede login (M3).
"""

from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.utils.cache import patch_vary_headers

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
    mesa = get_object_or_404(
        Mesa.objects.select_related('loja', 'jogo', 'organizador').com_contagens(), pk=pk,
    )
    estado = services.estado_da_mesa(mesa)
    jogadores = [
        inscricao.usuario
        for inscricao in mesa.inscricoes.filter(status=Inscricao.Status.CONFIRMADO)
        .select_related('usuario').order_by('entrou_em')
    ]
    url = request.build_absolute_uri(mesa.get_absolute_url())
    return render(request, 'mesas/mesa.html', {
        'mesa': mesa,
        'estado': estado,
        'jogadores': jogadores,
        'link_whatsapp': compartilhar.link_whatsapp(compartilhar.texto_da_mesa(mesa, estado, url)),
        'previa': {
            'titulo': mesa.titulo,
            'descricao': compartilhar.previa_da_mesa(mesa, estado),
            'url': url,
        },
    })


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
