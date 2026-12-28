"""A área da loja: os dias, fechar ou mudar uma data, cancelar várias mesas e a semana normal.

Só a equipe entra; mudar a semana normal é só do dono (services.mudar_semana).
As regras estão no services.py e o horário da loja, no horarios.py.
"""

from datetime import date, time, timedelta
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.cache import patch_vary_headers
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from . import compartilhar, demo, formatos, horarios, services
from .forms_da_loja import DIAS_A_FRENTE, DataDiferenteForm, EventoForm, SemanaForm
from .models import DataDiferente, EventoLoja, Loja, Mesa
from .views import _ir_para, _sem_acesso, pedido_parcial

MUITOS_DIAS = services.ANTECEDENCIA_MAXIMA.days  # até onde alguém pode ter criado mesa


def da_equipe(view):
    """Busca a loja pelo endereço e só deixa passar a equipe dela. Sem cache: a tela mostra o que há agora."""
    @never_cache
    @login_required
    @wraps(view)
    def conferida(request, slug, **kwargs):
        loja = get_object_or_404(Loja, slug=slug)
        if not loja.e_da_equipe(request.user):
            return _sem_acesso(request, 'Esta página é só para a equipe da loja.', loja.get_absolute_url())
        return view(request, loja, **kwargs)
    return conferida


@da_equipe
def dias(request, loja):
    """Os próximos 7 dias, ou os 30 em que dá para marcar mesa (?mais=1)."""
    demo.manter_em_dia()
    mais = 'mais' in request.GET
    dias = services.dias_da_equipe(loja, MUITOS_DIAS) if mais else services.dias_da_equipe(loja)
    return render(request, 'mesas/loja_dias.html', {'loja': loja, 'dias': dias, 'mais': mais, 'hoje': timezone.localdate()})


@da_equipe
def dia(request, loja, data):
    """As mesas de um dia, para marcar e cancelar (POST)."""
    hoje = timezone.localdate()
    if not hoje <= data <= hoje + timedelta(days=DIAS_A_FRENTE):
        raise Http404('Só de hoje em diante.')
    if request.method == 'POST':
        try:
            canceladas = services.cancelar_mesas(loja, _numeros(request, 'mesas'), request.user)
        except services.OperacaoRecusada as recusa:
            messages.error(request, ' '.join(recusa.messages))
        else:
            if canceladas:
                messages.success(request, _canceladas(canceladas))
                return _ir_para(request, _url_de_avisar(loja, data))
        return _ir_para(request, _url_do_dia(loja, data))
    return render(request, 'mesas/loja_dia.html', {'loja': loja, 'dia': services.dia_da_equipe(loja, data)})


@da_equipe
def fechar(request, loja):
    """Fechar ou mudar o horário de uma data, com as mesas que ficam no caminho.

    A cada mudança de data ou horário, o HTMX pede de novo só a lista de mesas.
    """
    if request.method == 'POST':
        return _gravar_data(request, loja)
    parcial = pedido_parcial(request)
    hoje = timezone.localdate()
    form = DataDiferenteForm(request.GET) if parcial else DataDiferenteForm(
        initial=_sugestao(loja, request.GET.get('dia', ''), hoje))
    contexto = _contexto_de_fechar(loja, form)
    if not parcial and 'dia' in request.GET:
        contexto['dia_de_origem'] = form.initial['de']  # volta para o dia; sem ele, a pessoa veio dos ajustes
    resposta = render(request, 'mesas/loja_fechar.html#atingidas' if parcial else 'mesas/loja_fechar.html', contexto)
    patch_vary_headers(resposta, ['HX-Request'])
    return resposta


def _sugestao(loja, dia, hoje):
    """Os valores que a tela traz. No dia fechado, já vem "Aberta em outro horário", com as horas da semana normal."""
    try:
        data = date.fromisoformat(dia)
    except ValueError:
        data = hoje
    if not horarios.Expediente.da_loja(loja, data, data).dia(data).fechada:
        return {'de': data}
    normal = loja.horarios.filter(dia=data.weekday()).first()
    abre, fecha = (normal.abre, normal.fecha) if normal else (time(14), time(22))
    return {'de': data, 'tipo': DataDiferente.Tipo.OUTRO,
            'das': abre.isoformat('minutes'), 'as_horas': fecha.isoformat('minutes')}


def _gravar_data(request, loja):
    form = DataDiferenteForm(request.POST)
    diferente = form.diferente(loja)
    marcadas = _numeros(request, 'mesas')
    if form.is_valid():
        try:
            canceladas = services.mudar_data(diferente, request.user, cancelar=marcadas, vistas=_numeros(request, 'vistas'))
        except services.OperacaoRecusada as recusa:
            form.add_error(None, recusa)
        else:
            frase = f'Loja {horarios.situacao(diferente).lower()} {horarios.periodo(diferente, com_no=True)}.'
            if canceladas:
                frase += f' {_canceladas(canceladas)}'
            messages.success(request, frase)
            para_onde = _url_de_avisar if canceladas else _url_do_dia
            return _ir_para(request, para_onde(loja, diferente.de))
    # Volta com o que a pessoa desmarcou. A mesa que ela ainda não viu aparece marcada.
    mantidas = set(_numeros(request, 'vistas')) - set(marcadas)
    contexto = _contexto_de_fechar(loja, form, mantidas)
    return render(request, 'mesas/loja_fechar.html#formulario' if pedido_parcial(request) else 'mesas/loja_fechar.html', contexto)


def _contexto_de_fechar(loja, form, mantidas=frozenset()):
    # O formulário ainda não enviado não tem dados: lê os valores sugeridos.
    completo = form if form.is_bound else DataDiferenteForm({nome: form[nome].value() for nome in form.fields})
    diferente = completo.diferente(loja)
    contexto = {'loja': loja, 'form': form, 'mantidas': mantidas, 'acao': 'Fechar', 'pergunta': ''}
    if not diferente:
        return contexto
    acao = 'Fechar'
    if diferente.tipo == DataDiferente.Tipo.OUTRO:
        acao = 'Mudar o horário'
    elif diferente.tipo == DataDiferente.Tipo.FECHADA:
        acao = 'Fechar o dia' if diferente.de == diferente.ate else 'Fechar os dias'
    horas = horarios.situacao(diferente).partition(' ')[2]  # "das 18h às 22h", ou nada
    verbo = 'Abrir' if diferente.tipo == DataDiferente.Tipo.OUTRO else 'Fechar'
    return contexto | {
        'atingidas': services.mesas_atingidas(diferente),
        'eventos': services.eventos_entre(loja, diferente.de, diferente.ate),
        'acao': acao,
        'pergunta': f'{verbo} {horarios.periodo(diferente)}{f", {horas}" if horas else ""}?',
    }


@require_POST
@da_equipe
def remover_data(request, loja, pk):
    """A data volta à semana normal. As mesas canceladas não voltam."""
    diferente = get_object_or_404(DataDiferente, pk=pk, loja=loja)
    volta = _url_do_dia(loja, max(diferente.de, timezone.localdate()))
    fora = services.remover_data(diferente, request.user)
    messages.success(request, 'A loja voltou ao horário normal.' + _ficaram_fora(fora))
    return _ir_para(request, volta)


@da_equipe
def ajustes(request, loja):
    hoje = timezone.localdate()
    return render(request, 'mesas/loja_ajustes.html', {
        'loja': loja,
        'e_dono': loja.e_dono(request.user),
        'semana': horarios.semana_agrupada(loja),
        'diferentes': [
            {'titulo': (formatos.dia_e_data(d.de) if d.de == d.ate else f'{d.de:%d/%m} a {d.ate:%d/%m}'),
             'detalhe': ' · '.join(filter(None, [horarios.situacao(d), d.motivo])),
             'url': _url_do_dia(loja, max(d.de, hoje))}
            for d in loja.datas_diferentes.filter(ate__gte=hoje)
        ],
    })


@da_equipe
def semana(request, loja):
    url_dos_ajustes = reverse('mesas:ajustes', kwargs={'slug': loja.slug})
    if not loja.e_dono(request.user):
        return _sem_acesso(request, 'Só o dono da loja muda a semana normal.', url_dos_ajustes)
    form = SemanaForm(request.POST or None, loja=loja)
    if request.method == 'POST' and form.is_valid():
        try:
            fora = services.mudar_semana(loja, form.semana(), request.user)
        except services.OperacaoRecusada as recusa:
            form.add_error(None, recusa)
        else:
            messages.success(request, 'Semana normal salva.' + _ficaram_fora(fora))
            return redirect(url_dos_ajustes)
    return render(request, 'mesas/loja_semana.html', {'loja': loja, 'form': form})


@da_equipe
def eventos(request, loja):
    demo.manter_em_dia()
    return render(request, 'mesas/loja_eventos.html', {'loja': loja, 'marcados': services.eventos_marcados(loja)})


@da_equipe
def marcar_evento(request, loja):
    form = EventoForm(request.POST or None, loja=loja)
    if request.method == 'POST' and form.is_valid():
        try:
            marcados, puladas = services.marcar_evento(form.evento(), request.user, form.cleaned_data['semanas'])
        except (services.OperacaoRecusada, services.CapacidadeExcedida) as recusa:
            form.add_error(None, recusa)
        else:
            frase = f'{marcados[0].titulo}: na agenda' + (f', em {len(marcados)} semanas.' if len(marcados) > 1 else '.')
            if puladas:
                frase += f' Sem ele em {", ".join(f"{data:%d/%m}" for data in puladas)}: a loja não abre nesse horário.'
            messages.success(request, frase)
            return redirect('mesas:eventos', slug=loja.slug)
    return render(request, 'mesas/loja_evento.html', {'loja': loja, 'form': form})


@require_POST
@da_equipe
def tirar_evento(request, loja, pk):
    """Tira um evento da agenda, ou todas as semanas dele (acao=todos). Volta para a tela de onde veio."""
    evento = get_object_or_404(EventoLoja, pk=pk, loja=loja)
    todos = request.POST.get('acao') == 'todos'
    services.tirar_evento(evento, request.user, todos=todos)
    messages.success(request, f'{evento.titulo}: fora da agenda.')
    volta = reverse('mesas:eventos', kwargs={'slug': loja.slug}) if todos else _url_do_dia(
        loja, max(timezone.localdate(evento.inicio), timezone.localdate()))
    return _ir_para(request, volta)


@da_equipe
def avisar(request, loja):
    """Quem ia jogar nas mesas que a loja cancelou, com um toque por pessoa.

    Ao voltar do WhatsApp, o HTMX pede de novo só a lista: ela mostra quem já
    foi avisado, também por outra pessoa da equipe.
    """
    mesas = services.mesas_para_avisar(loja)
    pessoas = [p for item in mesas for p in item.pessoas]
    com_celular = sum(bool(p.pessoa.celular) for p in pessoas)
    try:
        dia_de_origem = date.fromisoformat(request.GET.get('dia', ''))
    except ValueError:
        dia_de_origem = None
    url_da_loja = request.build_absolute_uri(loja.get_absolute_url())
    contexto = {
        'loja': loja, 'mesas': mesas, 'dia_de_origem': dia_de_origem,
        'avisadas': sum(p.avisada for p in pessoas if p.pessoa.celular), 'total': com_celular, 'sem_celular': len(pessoas) - com_celular,
        'link_do_grupo': compartilhar.link_whatsapp(
            compartilhar.texto_das_canceladas([item.mesa for item in mesas], url_da_loja)),
    }
    resposta = render(request, 'mesas/loja_avisar.html#lista' if pedido_parcial(request) else 'mesas/loja_avisar.html', contexto)
    patch_vary_headers(resposta, ['HX-Request'])
    return resposta


@da_equipe
def avisar_pessoa(request, loja, mesa, pessoa):
    """Marca a pessoa como avisada e abre a conversa com ela no WhatsApp, com o texto pronto.

    É um GET que grava, como o do check-in, e pelo mesmo motivo pode: repetir
    não muda nada, e só a equipe passa. Assim o número não fica escrito na
    página, e o celular abre o WhatsApp direto do toque.
    """
    achado = services.registrar_aviso(loja, mesa, pessoa, request.user)
    if not achado:
        raise Http404('Ninguém para avisar.')
    mesa, pessoa = achado
    texto = compartilhar.texto_do_cancelamento(mesa, pessoa, request.build_absolute_uri(loja.get_absolute_url()))
    return redirect(compartilhar.link_whatsapp(texto, pessoa.celular))


@never_cache
@login_required
def falar_com_quem_organiza(request, pk):
    """Abre a conversa da loja com quem organiza a mesa. O número não fica escrito na página."""
    mesa = get_object_or_404(Mesa.objects.select_related('loja', 'jogo', 'organizador'), pk=pk)
    if not mesa.loja.e_da_equipe(request.user):
        return _sem_acesso(request, 'Esta página é só para a equipe da loja.', mesa.get_absolute_url())
    if not services.da_para_falar_com_quem_organiza(mesa, request.user):
        raise Http404('Não dá para chamar quem organiza esta mesa.')
    texto = compartilhar.texto_para_quem_organiza(mesa, request.build_absolute_uri(mesa.get_absolute_url()))
    return redirect(compartilhar.link_whatsapp(texto, mesa.organizador.celular))


def _url_de_avisar(loja, dia):
    return f"{reverse('mesas:avisar', kwargs={'slug': loja.slug})}?dia={dia.isoformat()}"


def _numeros(request, campo):
    return [int(valor) for valor in request.POST.getlist(campo) if valor.isascii() and valor.isdigit()]


def _url_do_dia(loja, data):
    return reverse('mesas:dia', kwargs={'slug': loja.slug, 'data': data})


def _canceladas(mesas):
    return '1 mesa cancelada.' if len(mesas) == 1 else f'{len(mesas)} mesas canceladas.'


def _ficaram_fora(mesas):
    """As mesas que continuam marcadas fora do horário novo: a equipe decide o que fazer com cada uma."""
    if not mesas:
        return ''
    quais = '; '.join(f'{formatos.dia_curto(m.inicio)}, {formatos.hora(m.inicio)}, {m.titulo_com_jogo}' for m in mesas)
    comeco = '1 mesa ficou' if len(mesas) == 1 else f'{len(mesas)} mesas ficaram'
    return f' {comeco} fora do horário e continua{"" if len(mesas) == 1 else "m"} na agenda: {quais}.'
