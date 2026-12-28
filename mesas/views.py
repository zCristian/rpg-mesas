"""Páginas da loja e da mesa, as ações de entrar, sair e cancelar, e o check-in.

Views finas: buscam os objetos, pedem as regras ao services.py e os textos ao
compartilhar.py, e renderizam. As páginas são abertas; só as ações pedem login.

Ao HTMX, uma view devolve só um pedaço da página, pelo nome que ele tem nela:
"mesas/loja.html#agenda" é o {% partialdef agenda %} do loja.html.
"""

from datetime import time, timedelta
from functools import partial
from urllib.parse import urlencode, urlsplit

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.cache import patch_vary_headers
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from contas.celular import CelularForm

from . import acervo, catalogo, compartilhar, demo, qr, services
from .forms import DeQuem, MesaForm
from .horarios import Expediente
from .models import Inscricao, Jogo, Loja, Mesa
from .painel import PERIODO_PADRAO, PERIODOS, painel_da_loja, periodo_por_semanas

SO_A_EQUIPE = 'Este painel é só para a equipe da loja.'
ABAS_DA_ANALISE = {'pessoas': 'Pessoas', 'jogos': 'Jogos e mesas', 'horarios': 'Horários'}


CELULAR_GUARDADO = 'Pronto: se a loja cancelar a mesa, ela avisa você no WhatsApp.'


def home(request):
    """"O que você quer jogar?": um dado por tipo de jogo, e a lista de lojas (decisões de 2026-12-22 e 23).

    O dado leva para a agenda da loja já filtrada, então só aparece com uma loja
    só. Com a segunda, é preciso decidir para onde ele leva; até lá, fica a lista.
    """
    demo.manter_em_dia()
    agora = timezone.now()
    lojas = list(services.lojas_com_a_proxima_mesa(agora))
    dados = []
    if len(lojas) == 1:
        mesas = services.mesas_por_tipo(lojas[0], agora)
        dados = [{'tipo': tipo, 'nome': nome, 'mesas': mesas[tipo], 'url': f'{lojas[0].get_absolute_url()}?tipo={tipo}'}
                 for tipo, nome in Jogo.Tipo.choices]
    return render(request, 'mesas/home.html', {
        # Quem é da equipe entra direto no painel; o resto da página é o de qualquer jogador (2026-12-25).
        'minhas_lojas': Loja.objects.filter(membros__usuario=request.user).order_by('nome') if request.user.is_authenticated else [],
        'lojas': lojas,
        'dados': dados,
        'hoje': timezone.localdate(agora),
        'demonstracao': any(loja.demonstracao for loja in lojas),
    })


def loja(request, slug):
    """Agenda da loja. Com HTMX (o filtro RPG/tabuleiro), devolve só a agenda."""
    demo.manter_em_dia()
    loja = get_object_or_404(Loja, slug=slug)
    tipo = request.GET.get('tipo')
    if tipo not in Jogo.Tipo.values:
        tipo = None  # ?tipo= vazio ou inventado: mostra tudo
    agora = timezone.now()
    agenda = services.agenda_da_loja(loja, tipo=tipo, agora=agora, usuario=request.user)

    url_da_loja = loja.get_absolute_url()
    contexto = {
        'loja': loja,
        'e_da_equipe': loja.e_da_equipe(request.user),  # mostra o link do painel
        'tem_acervo': loja.acervo.exists(),
        'agenda': agenda,
        'sem_mesas': not any(dia.itens for dia in agenda),  # só avisos da loja também conta como vazia
        'hoje': timezone.localdate(agora),
        'tipo_rotulo': {Jogo.Tipo.RPG: 'RPG', Jogo.Tipo.TABULEIRO: 'tabuleiro'}.get(tipo, ''),  # no meio da frase
        'filtros': [
            {'rotulo': rotulo, 'url': f'{url_da_loja}?tipo={valor}' if valor else url_da_loja, 'ativo': valor == tipo}
            for valor, rotulo in [(None, 'Tudo'), *Jogo.Tipo.choices]
        ],
    }

    if pedido_parcial(request):
        resposta = render(request, 'mesas/loja.html#agenda', contexto)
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
    return _participar(request, pk, partial(services.entrar_na_mesa, origem=_origem(request, pk)))


@require_POST
def sair(request, pk):
    """Sai da mesa ou da lista de espera."""
    return _participar(request, pk, services.sair_da_mesa)


@require_POST
def cancelar(request, pk):
    """Quem organiza ou a loja cancela a mesa. Muda a página toda, então recarrega em vez de trocar um pedaço."""
    mesa = get_object_or_404(Mesa, pk=pk)
    if not request.user.is_authenticated:
        return _ir_para(request, _url_de_entrar(mesa))
    try:
        services.cancelar_mesa(mesa, request.user)
    except services.OperacaoRecusada as recusa:
        messages.error(request, ' '.join(recusa.messages))
    return _ir_para(request, mesa.get_absolute_url())


@require_POST
def celular(request, pk):
    """A resposta à pergunta do celular, na página da mesa: o número, ou "Agora não"."""
    mesa = get_object_or_404(Mesa, pk=pk)
    if not request.user.is_authenticated:
        return _ir_para(request, _url_de_entrar(mesa))
    form = CelularForm(request.POST)
    guardou = request.POST.get('acao') != 'agora_nao' and form.is_valid()
    if guardou:
        request.user.celular = form.cleaned_data['celular']
    if guardou or request.POST.get('acao') == 'agora_nao':
        request.user.celular_respondido = True
        request.user.save(update_fields=['celular', 'celular_respondido'])
    if not pedido_parcial(request):
        if guardou:
            messages.success(request, CELULAR_GUARDADO)
        elif not request.user.celular_respondido:
            messages.error(request, ' '.join(form.errors['celular']))
        return redirect(mesa)
    contexto = _contexto_da_mesa(request, pk) | {'form_celular': form, 'aconteceu': CELULAR_GUARDADO if guardou else ''}
    resposta = render(request, 'mesas/mesa.html#corpo', contexto)
    patch_vary_headers(resposta, ['HX-Request'])
    return resposta


@never_cache
@login_required
def checkin(request, pk, token):
    """O QR code da mesa abre esta página, e abrir já confirma a presença (sem botão a mais).

    É um GET que grava, o que normalmente se evita. Aqui pode: repetir dá o
    mesmo resultado, e só vale para a pessoa logada e com o código secreto da
    mesa. Um robô que abra o link (como a prévia do WhatsApp) não está logado.
    Sem login, o @login_required leva à tela de entrar e volta para cá.
    """
    mesa = get_object_or_404(Mesa.objects.select_related('loja', 'jogo'), pk=pk)
    try:
        inscricao, novo = services.fazer_checkin(mesa, request.user, token)
    except services.OperacaoRecusada as recusa:
        if recusa.code == 'token_invalido':
            raise Http404('QR code de outra mesa.')
        contexto = {'erro': ' '.join(recusa.messages),
                    'dica': 'Fale com quem organiza.' if recusa.code == 'nao_inscrito' else ''}
    else:
        contexto = {'checkin_em': inscricao.checkin_em, 'novo': novo}
    return render(request, 'mesas/checkin.html', {'mesa': mesa, **contexto})


@login_required
def painel(request, slug):
    """Painel da loja, só para a equipe: o que ela olha toda semana, sempre das últimas 4 semanas."""
    demo.manter_em_dia()
    loja = get_object_or_404(Loja, slug=slug)
    if not loja.e_da_equipe(request.user):
        return _sem_acesso(request, SO_A_EQUIPE, loja.get_absolute_url())
    return render(request, 'mesas/painel.html', {
        'loja': loja,
        'painel': painel_da_loja(loja),
        'para_divulgar': [
            {'mesa': item.mesa, 'ocupadas': item.mesa.vagas - item.mesa.vagas_restantes,
             'link': compartilhar.link_whatsapp(compartilhar.texto_da_mesa(
                 item.mesa, item.estado, request.build_absolute_uri(item.mesa.get_absolute_url())))}
            for item in services.mesas_que_precisam_de_gente(loja)
        ],
        'falta_avisar': sum(p.falta for item in services.mesas_para_avisar(loja) for p in item.pessoas),
    })


@login_required
def analise(request, slug):
    """A análise completa, só para a equipe: três assuntos (?ver=) e o período (?semanas=).

    Com HTMX (a troca de período), devolve só o bloco do período.
    """
    demo.manter_em_dia()
    loja = get_object_or_404(Loja, slug=slug)
    if not loja.e_da_equipe(request.user):
        return _sem_acesso(request, SO_A_EQUIPE, loja.get_absolute_url())
    periodo = periodo_por_semanas(request.GET.get('semanas'))
    ver = request.GET.get('ver')
    if ver not in ABAS_DA_ANALISE:
        ver = next(iter(ABAS_DA_ANALISE))

    def endereco(aba, opcao):
        url = f"{reverse('mesas:analise', kwargs={'slug': loja.slug})}?ver={aba}"
        return url if opcao == PERIODO_PADRAO else f'{url}&semanas={opcao.semanas}'

    contexto = {
        'loja': loja,
        'painel': painel_da_loja(loja, periodo),
        'ver': ver,
        'abas': [{'rotulo': rotulo, 'ativo': aba == ver, 'url': endereco(aba, periodo)}
                 for aba, rotulo in ABAS_DA_ANALISE.items()],
        'periodos': [{'rotulo': opcao.rotulo, 'ativo': opcao == periodo, 'url': endereco(ver, opcao)}
                     for opcao in PERIODOS],
    }
    modelo = 'mesas/analise.html#periodo' if pedido_parcial(request) else 'mesas/analise.html'
    resposta = render(request, modelo, contexto)
    patch_vary_headers(resposta, ['HX-Request'])
    return resposta


@never_cache
@login_required
def qr_da_mesa(request, pk):
    """O QR do check-in, para mostrar no celular ou imprimir, com a lista de quem já chegou.

    Só a equipe da loja: quem mais visse o QR poderia mandar uma foto dele, e
    os jogadores fariam check-in de casa.
    """
    mesa = get_object_or_404(Mesa.objects.select_related('loja', 'jogo', 'organizador'), pk=pk)
    if not mesa.loja.e_da_equipe(request.user):
        return _sem_acesso(request, 'Só a equipe da loja mostra o QR code do check-in.', mesa.get_absolute_url())
    endereco = request.build_absolute_uri(
        reverse('mesas:checkin', kwargs={'pk': mesa.pk, 'token': mesa.checkin_token})
    )
    return render(request, 'mesas/qr.html', {'mesa': mesa, 'qr': qr.svg(endereco), **_presenca(mesa)})


@never_cache
def presenca_da_mesa(request, pk):
    """Quem já chegou (HTMX): a tela do QR e a página da mesa pedem a cada 5 s, até a mesa acabar."""
    mesa = get_object_or_404(Mesa.objects.select_related('loja'), pk=pk)
    if not mesa.acompanhada_por(request.user):
        # Sessão vencida ou sem acesso: 286 é o código que manda o HTMX parar de perguntar.
        return HttpResponse(status=286)
    if mesa.status == Mesa.Status.CANCELADA:
        # Cancelada com a tela aberta: recarrega a página em que a pessoa está, que muda inteira.
        return HttpResponse(headers={'HX-Refresh': 'true'})
    resposta = render(request, 'mesas/qr.html#presenca', {'mesa': mesa, **_presenca(mesa)})
    patch_vary_headers(resposta, ['HX-Request'])
    return resposta


@login_required
def minhas_mesas(request):
    """As mesas da pessoa: próximas (organiza, joga ou espera), canceladas e passadas."""
    proximas, canceladas, passadas = services.mesas_da_pessoa(request.user)
    return render(request, 'mesas/minhas_mesas.html', {
        'proximas': proximas, 'canceladas': canceladas, 'passadas': passadas,
    })


@login_required
def meus_jogos(request):
    """O histórico de quem está logado: quantas vezes jogou cada jogo."""
    jogos = services.jogos_da_pessoa(request.user)
    return render(request, 'mesas/meus_jogos.html', {'jogos': jogos, 'mesas': sum(item.vezes for item in jogos)})


@login_required
def criar_mesa(request):
    """Formulário de criar mesa; a mesa é publicada na hora (sem aprovação da loja)."""
    lojas = Loja.objects.order_by('nome')
    loja_inicial = lojas.filter(slug=request.GET.get('loja')).first() or (lojas.first() if lojas.count() == 1 else None)
    hoje = timezone.localdate()
    ultimo = hoje + services.ANTECEDENCIA_MAXIMA
    expedientes = {loja.pk: Expediente.da_loja(loja, hoje, ultimo) for loja in lojas}
    dia, horario = hoje + timedelta(days=1), time(19)
    if loja_inicial:  # o primeiro dia em que ela abre; no domingo, até as 20h, sugere 17h
        dia, horario = expedientes[loja_inicial.pk].sugestao(dia, ultimo, horario, timedelta(hours=3))
    jogo = Jogo.objects.filter(slug=request.GET.get('jogo', '')).first()  # veio da página do jogo, no acervo
    form = MesaForm(request.POST or None, initial={
        'jogo': jogo and jogo.nome,
        'loja': loja_inicial, 'dia': dia, 'horario': horario.isoformat('minutes'),
    }, usuario=request.user)
    if request.method == 'POST' and form.is_valid():
        try:
            mesa = services.criar_mesa(organizador=request.user, **form.dados_da_mesa())
        except ValidationError as recusa:
            form.mostrar_recusa(recusa)
        else:
            messages.success(request, 'Mesa criada! Agora chame o pessoal.')
            return redirect(mesa)
    estimativa = _estimativa(MesaForm({nome: form[nome].value() for nome in form.fields}), request.user)
    if estimativa and form.has_error('horario'):
        # A recusa (loja cheia, conflito) já está no campo do horário: não repete na caixa.
        estimativa |= {'conflito': None, 'livres': None, 'fechada': '', 'copias': ''}
    elif estimativa and request.method == 'GET':
        # O dia e o horário ainda são os sugeridos: só o custo. Os avisos de conflito
        # e de lugares vêm quando a pessoa mexe no formulário (estimativa_da_mesa).
        estimativa |= {'conflito': None, 'livres': None, 'fechada': '', 'copias': ''}
    return render(request, 'mesas/criar_mesa.html', {
        'form': form, 'estimativa': estimativa,
        # Antes de preencher tudo para nada. No envio, quem recusa é o services.criar_mesa.
        'limite': (services.LIMITE_DE_QUEM_E_NOVO if request.method == 'GET' and loja_inicial
                   and services.no_limite_de_quem_e_novo(request.user, loja_inicial) else ''),
        # O static/js/horarios.js só deixa escolher os dias e as horas em que a loja abre.
        'abertas': {pk: opcoes for pk, expediente in expedientes.items() if (opcoes := expediente.opcoes(hoje, ultimo))},
    })


@login_required
def estimativa_da_mesa(request):
    """Custo por pessoa e lugares livres, enquanto a pessoa preenche (HTMX, a cada mudança)."""
    resposta = render(request, 'mesas/criar_mesa.html#estimativa',
                      {'estimativa': _estimativa(MesaForm(request.GET), request.user)})
    patch_vary_headers(resposta, ['HX-Request'])
    return resposta


@staff_member_required
def componentes(request):
    """Catálogo dos componentes, com exemplos de mentira (mesas/catalogo.py). Só a equipe do site vê.

    Sem login de equipe, o Django manda para o login do admin e volta.
    """
    if request.method == 'POST':
        # Os botões de exemplo enviam para cá: o catálogo só avisa, e não muda nada.
        messages.info(request, 'O botão enviou. No catálogo, ele não muda nada.')
        return _ir_para(request, reverse('mesas:componentes'))
    return render(request, 'mesas/componentes.html', catalogo.exemplos(request.GET.get('filtro')))


def _estimativa(form, usuario):
    """O que dá para prever com os campos já válidos (os outros podem estar vazios).

    - Custo, com a mesa cheia: precisa da loja, das vagas e da duração.
    - Lugares livres e conflito de horário: precisam também do dia e do horário.
    """
    form.is_valid()  # o cleaned_data guarda só os campos válidos
    dados = form.cleaned_data
    if not {'loja', 'vagas', 'duracao'} <= dados.keys():
        return None
    loja, vagas, duracao = dados['loja'], dados['vagas'], timedelta(minutes=dados['duracao'])
    estimativa = {'vagas': vagas}
    if {'dia', 'horario'} <= dados.keys():
        inicio, fim = form.inicio_e_fim()
        livres = services.lugares_livres(loja, inicio, fim)
        estimativa |= {
            'fechada': services.fora_do_horario(loja, inicio, fim),
            'livres': livres,
            'jogadores_livres': max(livres - 1, 0),  # o organizador ocupa um lugar
            'conflito': services.conflito_de_horario(usuario, inicio, fim),
            'copias': (acervo.aviso_de_copias(loja, dados['jogo'], inicio, fim)
                       if form.com_acervo and 'jogo' in dados and dados['de_quem'] == DeQuem.LOJA else ''),
        }
    else:
        inicio = timezone.now()
    mesa = Mesa(loja=loja, vagas=vagas, inicio=inicio, fim=inicio + duracao)
    return estimativa | {'mesa': mesa, 'custo': mesa.custo_dividido_por(vagas + 1)}


def _participar(request, pk, operacao):
    mesa = get_object_or_404(Mesa, pk=pk)
    if not request.user.is_authenticated:
        # O botão só aparece para quem entrou no site; aqui chega quem teve a sessão vencida.
        return _ir_para(request, _url_de_entrar(mesa, _origem(request, pk)))
    antes = mesa.inscricoes.filter(usuario=request.user).values_list('status', flat=True).first()
    erro = aconteceu = ''
    try:
        inscricao = operacao(mesa, request.user)
    except services.OperacaoRecusada as recusa:
        erro = ' '.join(recusa.messages)
    else:
        aconteceu = _o_que_aconteceu(antes, inscricao.status, request.POST.get('acao'))

    if not pedido_parcial(request):  # sem JavaScript: formulário comum
        if erro:
            messages.error(request, erro)
        elif aconteceu:
            messages.info(request, aconteceu)
        return redirect(mesa)
    resposta = render(request, 'mesas/mesa.html#corpo', _contexto_da_mesa(request, pk) | {'erro': erro, 'aconteceu': aconteceu})
    patch_vary_headers(resposta, ['HX-Request'])
    return resposta


def _o_que_aconteceu(antes, depois, acao):
    """O que contar depois de entrar ou sair, quando o lugar da pessoa na página não basta.

    Quem entra lê "Você está na mesa!", e isso já confirma. Quem sai não teria
    nada na tela. E quem tocou em "Entrar na mesa" e caiu na lista de espera
    precisa saber por quê: outra pessoa chegou antes.
    """
    if depois == Inscricao.Status.CANCELADO:
        return 'Você saiu da lista de espera.' if antes == Inscricao.Status.ESPERA else 'Você saiu da mesa.'
    if depois == Inscricao.Status.ESPERA and acao == services.Acao.ENTRAR:
        return 'A última vaga acabou de ser ocupada.'
    return ''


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
    participacao = services.participacao_na_mesa(mesa, request.user, estado, agora=agora)
    origem = _origem(request, pk)
    return {
        **(_presenca(mesa, agora) if participacao.ve_chegadas else {}),
        'mesa': mesa,
        'estado': estado,
        'participacao': participacao,
        # Uma vez só, depois de ter lugar numa mesa: antes, atrapalharia a entrada (2026-12-25).
        'pedir_celular': (participacao.papel and estado.aceita_inscricao
                          and not request.user.celular and not request.user.celular_respondido),
        'form_celular': CelularForm(),
        'falar_com_quem_organiza': (participacao.pode_mostrar_qr
                                    and services.da_para_falar_com_quem_organiza(mesa, request.user, agora)),
        'custo': mesa.custo_por_pessoa(entrando=participacao.pode_entrar),
        # Quem organiza, com vaga: chamar gente é o botão principal. Se também é da
        # equipe da loja, com o check-in aberto o principal é o QR.
        'chamar_primeiro': (participacao.papel == 'organizador'
                            and not (participacao.checkin_aberto and participacao.pode_mostrar_qr)
                            and estado.situacao == services.Situacao.VAGAS),
        # A loja cancelou a mesa de outra pessoa: a equipe lê quem precisa avisar.
        'avisar_quem_organiza': (mesa.cancelada_pela_loja and participacao.papel != 'organizador'
                                 and mesa.loja.e_da_equipe(request.user)),
        'jogadores': jogadores,
        'origem': origem,
        'url_de_entrar': _url_de_entrar(mesa, origem),
        'link_whatsapp': compartilhar.link_whatsapp(compartilhar.texto_da_mesa(mesa, estado, url)),
        # Só para quem tem lugar, até o check-in abrir: depois, a pessoa já está a caminho.
        'link_agenda': (compartilhar.link_da_agenda(mesa, url)
                        if participacao.tem_lugar and estado.aceita_inscricao and not participacao.checkin_aberto else ''),
        'previa': {
            'titulo': mesa.titulo_com_jogo,
            'descricao': compartilhar.previa_da_mesa(mesa, estado),
            'url': url,
        },
    }


def _presenca(mesa, agora=None):
    """Quem tem lugar na mesa e quem já fez check-in, para a tela do QR e a página da mesa."""
    agora = agora or timezone.now()
    inscricoes = list(
        mesa.inscricoes.filter(status=Inscricao.Status.CONFIRMADO).select_related('usuario').order_by('entrou_em')
    )
    return {
        'inscricoes': inscricoes,
        'chegaram': sum(1 for inscricao in inscricoes if inscricao.checkin_em),
        'checkin_aberto': mesa.status == Mesa.Status.ABERTA and mesa.checkin_aberto(agora),
        'encerrada': mesa.encerrada(agora),
    }


def _sem_acesso(request, motivo, voltar):
    return render(request, 'mesas/sem_acesso.html', {'motivo': motivo, 'voltar': voltar}, status=403)


def _url_de_entrar(mesa, origem=''):
    """Tela de entrar no site, voltando para a mesa depois (sem entrar nela sozinho).

    Leva a origem junto ("/m/12/?de=agenda"): na volta do Google, já não dá para saber de onde a pessoa veio.
    """
    volta = mesa.get_absolute_url() + (f'?de={origem}' if origem else '')
    return f"{reverse('account_login')}?{urlencode({'next': volta})}"


def _origem(request, pk):
    """Por onde a pessoa chegou à mesa: 'agenda' (achou no site), 'link' ou '' (não dá para saber).

    Vale o último caminho antes de entrar (decisão de 2026-12-25). O navegador
    conta a página anterior quando ela é do próprio site; quem vem do WhatsApp
    chega sem nenhuma. Nada fica guardado em cookie: a resposta vai no formulário
    do botão e no endereço de volta do login.
    """
    guardada = request.POST.get('origem') if request.method == 'POST' else request.GET.get('de')
    if guardada in Inscricao.Origem.values:
        return guardada
    if request.method == 'POST':
        return ''
    anterior = urlsplit(request.headers.get('Referer', ''))
    if anterior.netloc != request.get_host():
        return Inscricao.Origem.LINK.value
    # Da própria mesa, do login ou do perfil: a pessoa já estava aqui.
    if anterior.path.startswith((reverse('mesas:mesa', args=[pk]), '/contas/', '/perfil/')):
        return ''
    return Inscricao.Origem.AGENDA.value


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
