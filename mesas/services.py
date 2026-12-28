"""Regras de negócio do app mesas.

Regras que olham outras linhas do banco ou o relógio (nota "10 - Modelos de
dados" do vault):

- ocupação da loja: o pico de lugares ocupados num horário (este arquivo);
- capacidade: evento ou redução de lugares só se couber (este arquivo);
- vagas disponíveis e agenda da loja, que as páginas públicas mostram (este arquivo);
- criar e cancelar mesa, entrar e sair, lista de espera (este arquivo, M3);
- check-in, a confirmação de presença pelo QR da mesa (este arquivo, M4);
- fechar datas, mudar a semana e cancelar várias mesas (este arquivo, área da loja).

Os números do painel da loja, que só leem, ficam em painel.py; quando a
loja abre, em horarios.py.

Por que um módulo separado, e não métodos nos modelos ou nas views:
- as views ficam finas: recebem a requisição, chamam um serviço e
  renderizam a resposta (HTML completo ou parcial HTMX);
- a mesma regra serve à view, ao admin, ao comando `seed_demo` e aos testes;
- os testes (em mesas/tests/) chamam estas funções diretamente, sem tela.

Convenção: funções simples que recebem objetos, usam `transaction.atomic()`
quando alteram mais de um registro e levantam uma exceção quando a regra é
violada. As que dependem do relógio recebem `agora=None`.
"""

import secrets
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from enum import StrEnum
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Exists, Min, OuterRef, Prefetch, Q
from django.utils import timezone

from . import avisos, formatos
from .horarios import Aviso, DiaDaLoja, Expediente
from .acervo import guardar_jogo
from .models import (
    JANELA_CHECKIN, TRAVA_SAIDA, AvisoDeCancelamento, DataDiferente, EventoLoja, HorarioDaSemana, Inscricao, Jogo, Loja, Mesa,
)

DIAS_DA_AGENDA = 7  # a agenda mostra hoje e os 7 dias seguintes
ANTECEDENCIA_MAXIMA = timedelta(days=30)  # mesa pode ser marcada até 30 dias à frente

ATIVAS = (Inscricao.Status.CONFIRMADO, Inscricao.Status.ESPERA)

# Recusas que a página da mesa também mostra, no lugar do botão.
ESPERA_FECHADA = 'A mesa está sem lugar, e a lista de espera fechou 30 min antes do início.'
SAIDA_FECHADA = 'A saída fechou 30 min antes do início. Se não puder vir, avise quem organiza.'
SAIDA_DEPOIS_DO_CHECKIN = 'Você já fez check-in: a presença está registrada. Se precisar ir embora, avise quem organiza.'
CHECKIN_SO_COM_LUGAR = 'Você está na lista de espera: só quem tem lugar na mesa faz check-in.'


class CapacidadeExcedida(ValidationError):
    """A operação faria a loja passar do limite de lugares em algum horário.

    É um ValidationError: formulários (e o admin) mostram a mensagem sozinhos.
    """


class OperacaoRecusada(ValidationError):
    """Uma regra impede a operação (entrar, sair, criar ou cancelar mesa).

    A mensagem é para a pessoa e vai direto para a tela: diz o que aconteceu
    e, quando dá, o que fazer.
    """


@dataclass(frozen=True)
class Ocupante:
    """Algo que ocupa lugares da loja durante [inicio, fim): uma mesa ou um evento."""

    objeto: Mesa | EventoLoja
    inicio: datetime
    fim: datetime
    lugares: int

    def __str__(self):
        tipo = 'Mesa' if isinstance(self.objeto, Mesa) else 'Evento'
        return f'{tipo} "{self.objeto}" ({_hora(self.inicio)}–{_hora(self.fim)}, {_lugares(self.lugares)})'


@dataclass(frozen=True)
class Pico:
    """O momento de maior ocupação: quantos lugares, quando e quem ocupa."""

    lugares: int
    instante: datetime
    ocupantes: tuple[Ocupante, ...]


def ocupantes(loja, inicio, fim=None, excluir_evento=None):
    """Mesas abertas e eventos da loja que se cruzam com [inicio, fim).

    `excluir_evento`: ao editar um evento, ele não conta (senão contaria duas
    vezes: a versão antiga, que está no banco, e a nova).
    """
    mesas = (
        Mesa.objects.abertas()
        .filter(loja=loja)
        .no_intervalo(inicio, fim)
        # Conta os confirmados na mesma consulta, em vez de uma por mesa.
        .annotate(n_confirmados=Count(
            'inscricoes', filter=Q(inscricoes__status=Inscricao.Status.CONFIRMADO)
        ))
    )
    eventos = EventoLoja.objects.filter(loja=loja, lugares__gt=0).no_intervalo(inicio, fim)
    if excluir_evento is not None and excluir_evento.pk:
        eventos = eventos.exclude(pk=excluir_evento.pk)

    # Mesa ocupa organizador + confirmados (o mesmo que Mesa.ocupacao).
    return (
        [Ocupante(m, m.inicio, m.fim, 1 + m.n_confirmados) for m in mesas]
        + [Ocupante(e, e.inicio, e.fim, e.lugares) for e in eventos]
    )


def pico_de_ocupacao(loja, inicio, fim=None, excluir_evento=None):
    """O momento de maior ocupação da loja dentro de [inicio, fim).

    Sem `fim`: daqui para a frente, sem limite.

    Não basta somar tudo que cruza o intervalo: A (19h–21h) e B (21h–23h)
    cruzam 20h–22h, mas nunca acontecem juntas. A ocupação só sobe quando
    algo começa, então o pico está no próprio `inicio` ou no início de alguma
    mesa/evento dentro do intervalo; basta medir nesses instantes.
    """
    return _pico(ocupantes(loja, inicio, fim, excluir_evento), inicio, fim)


def _pico(lista, inicio, fim=None):
    """O cálculo do `pico_de_ocupacao` sobre ocupantes já buscados.

    Separado para a agenda: ela busca os ocupantes da semana uma vez só e
    calcula o pico de cada mesa em memória, sem uma consulta por mesa.
    """
    dentro = [o for o in lista if o.fim > inicio and (fim is None or o.inicio < fim)]
    instantes = {inicio} | {o.inicio for o in dentro if o.inicio > inicio}

    pico = Pico(lugares=0, instante=inicio, ocupantes=())
    for instante in sorted(instantes):
        ativos = tuple(o for o in dentro if o.inicio <= instante < o.fim)
        total = sum(o.lugares for o in ativos)
        if total > pico.lugares:
            pico = Pico(lugares=total, instante=instante, ocupantes=ativos)
    return pico


def ocupacao_maxima(loja, inicio, fim=None, excluir_evento=None):
    """Quantos lugares da loja estão ocupados no pior momento de [inicio, fim)."""
    return pico_de_ocupacao(loja, inicio, fim, excluir_evento).lugares


def validar_evento(loja, inicio, fim, lugares, evento=None, agora=None):
    """Recusa (CapacidadeExcedida) um evento que não caiba no horário.

    Eventos são marcados antes das mesas e por isso costumam caber; se não
    couber, a loja resolve com os organizadores antes (nota 10, "Mudanças de
    capacidade"). Só a parte futura conta: o passado não muda mais.
    `evento`: o próprio evento, quando for uma edição.
    """
    agora = agora or timezone.now()
    inicio = max(inicio, agora)
    if lugares == 0 or inicio >= fim:
        return  # só informativo, ou já acabou

    pico = pico_de_ocupacao(loja, inicio, fim, excluir_evento=evento)
    if pico.lugares + lugares > loja.lugares:
        raise CapacidadeExcedida(
            f'O evento não cabe: {_data_hora(pico.instante)} a loja já tem '
            f'{pico.lugares} de {loja.lugares} lugares ocupados, e o evento precisa de '
            f'{lugares}. Ocupando esse horário: {_listar(pico.ocupantes)}. '
            'Combine com os organizadores (ou cancele mesas) antes de cadastrar o evento.',
            code='capacidade_excedida',
        )


def validar_lugares_da_loja(loja, novos_lugares, agora=None):
    """Recusa (CapacidadeExcedida) reduzir os lugares abaixo do que já está ocupado.

    Olha daqui para a frente: mesas e eventos que ainda não acabaram.
    """
    agora = agora or timezone.now()
    pico = pico_de_ocupacao(loja, agora)
    if pico.lugares > novos_lugares:
        raise CapacidadeExcedida(
            f'Não dá para reduzir para {_lugares(novos_lugares)}: {_data_hora(pico.instante)} '
            f'a ocupação já chega a {pico.lugares}. Ocupando esse horário: '
            f'{_listar(pico.ocupantes)}.',
            code='capacidade_excedida',
        )


# --- Formatação das mensagens (no fuso da loja, America/Sao_Paulo) ---

# --- Vagas e agenda (o que as páginas públicas mostram) ---

class Situacao(StrEnum):
    """O que uma pessoa encontra ao abrir a mesa agora."""

    VAGAS = 'vagas'            # dá para entrar como confirmado
    LOTADA = 'lotada'          # a mesa não tem vaga (sobra a lista de espera)
    LOJA_CHEIA = 'loja_cheia'  # a mesa tem vaga, mas a loja não tem lugar no horário
    ANDAMENTO = 'andamento'    # já começou: não entra mais ninguém
    ENCERRADA = 'encerrada'
    CANCELADA = 'cancelada'


@dataclass(frozen=True)
class EstadoDaMesa:
    situacao: Situacao
    vagas: int   # quantas pessoas ainda entram como confirmadas agora (0 se ninguém)
    espera: int  # quantas estão na lista de espera

    @property
    def aceita_inscricao(self):
        """Ainda não começou: dá para entrar (com vaga) ou ir para a espera."""
        return self.situacao in (Situacao.VAGAS, Situacao.LOTADA, Situacao.LOJA_CHEIA)


def estado_da_mesa(mesa, agora=None):
    """Situação e vagas disponíveis de uma mesa (a página da mesa usa).

    Vagas disponíveis = o menor entre as vagas da mesa e os lugares livres da
    loja no horário dela. Ex.: loja com 20 lugares; torneio usando 12 e uma
    mesa de D&D com 4 pessoas no mesmo horário; a Tormenta tem 4 vagas e 1
    inscrito (ocupa 2). Pico: 12 + 4 + 2 = 18 → sobram 2 lugares → "2 vagas",
    não 3. É a mesma conta que o "entrar" (M3) vai usar, então a página nunca
    promete uma vaga que o botão não cumpre.
    """
    agora = agora or timezone.now()
    lista = []
    if mesa.status == Mesa.Status.ABERTA and agora < mesa.inicio:
        lista = ocupantes(mesa.loja, mesa.inicio, mesa.fim)
    return _estado(mesa, lista, agora)


def _estado(mesa, lista, agora):
    """O `estado_da_mesa` com os ocupantes já buscados (a agenda busca uma vez só)."""
    espera = mesa.na_espera
    if mesa.status == Mesa.Status.CANCELADA:
        return EstadoDaMesa(Situacao.CANCELADA, 0, espera)
    if mesa.encerrada(agora):
        return EstadoDaMesa(Situacao.ENCERRADA, 0, espera)
    if mesa.em_andamento(agora):
        return EstadoDaMesa(Situacao.ANDAMENTO, 0, espera)

    # O pico já inclui esta mesa (organizador + confirmados): entrar soma 1.
    livres = mesa.loja.lugares - _pico(lista, mesa.inicio, mesa.fim).lugares
    vagas = max(0, min(mesa.vagas_restantes, livres))
    if vagas:
        return EstadoDaMesa(Situacao.VAGAS, vagas, espera)
    if mesa.lotada:
        return EstadoDaMesa(Situacao.LOTADA, 0, espera)
    return EstadoDaMesa(Situacao.LOJA_CHEIA, 0, espera)


@dataclass(frozen=True)
class ItemDaAgenda:
    """Uma linha da agenda: uma mesa (com o seu estado) ou um evento da loja."""

    inicio: datetime
    fim: datetime
    mesa: Mesa | None = None
    estado: EstadoDaMesa | None = None
    custo: Decimal | None = None  # quanto paga a pessoa que está olhando (Mesa.custo_por_pessoa)
    evento: EventoLoja | None = None


@dataclass(frozen=True)
class DiaDaAgenda:
    data: date
    itens: tuple[ItemDaAgenda, ...]
    avisos: tuple[Aviso, ...] = ()  # a loja fechada ou em outro horário


def _fim_da_agenda(agora):
    """A meia-noite que fecha o 7º dia depois de hoje, no fuso da loja."""
    dia = timezone.localdate(agora) + timedelta(days=DIAS_DA_AGENDA + 1)
    return timezone.make_aware(datetime.combine(dia, time.min))


def lojas_com_a_proxima_mesa(agora=None):
    """As lojas da página inicial. Cada uma traz em `proxima` o início da próxima mesa aberta que
    ainda não começou, lotada ou não (None se não há)."""
    agora = agora or timezone.now()
    futuras = Q(mesas__status=Mesa.Status.ABERTA, mesas__inicio__gt=agora)
    return Loja.objects.annotate(proxima=Min('mesas__inicio', filter=futuras))


def mesas_por_tipo(loja, agora=None):
    """Quantas mesas de cada tipo a agenda mostra: {'rpg': 4, 'tabuleiro': 4}.

    Na mesma janela da agenda: o dado da página inicial leva para ela já
    filtrada, e o número tem de ser o que a pessoa vai encontrar.
    """
    agora = agora or timezone.now()
    contagem = dict(
        Mesa.objects.abertas().filter(loja=loja).no_intervalo(agora, _fim_da_agenda(agora))
        .order_by().values_list('jogo__tipo').annotate(Count('pk'))
    )
    return {tipo: contagem.get(tipo, 0) for tipo in Jogo.Tipo.values}


def agenda_da_loja(loja, tipo=None, agora=None, usuario=None):
    """Mesas abertas e eventos da loja, de agora até o fim do 7º dia, por dia.

    - Janela: de `agora` até a meia-noite que fecha o 7º dia depois de hoje
      (terça 15h → até a meia-noite da terça seguinte). O `seed_demo` marca
      mesas de 1 a 7 dias à frente, e todas aparecem.
    - Mesa que já começou e não acabou entra (situação ANDAMENTO), no dia de hoje.
    - Mesa cancelada não entra. Dias sem nada não aparecem, a não ser que a loja
      feche ou mude de horário: aí o aviso diz por quê.
    - `tipo` ('rpg' ou 'tabuleiro') filtra as mesas pelo jogo; os eventos
      entram sempre, porque valem para a loja toda.
    - Os dias são os do fuso da loja (America/Sao_Paulo): uma mesa às 22h
      fica no dia dela, mesmo sendo 1h do dia seguinte em UTC.
    - `usuario` é quem está olhando: o preço muda para quem já está na mesa.
    """
    agora = agora or timezone.now()
    hoje = timezone.localdate(agora)
    fim_da_janela = _fim_da_agenda(agora)

    mesas = (
        Mesa.objects.abertas()
        .filter(loja=loja)
        .no_intervalo(agora, fim_da_janela)
        .select_related('loja', 'jogo', 'organizador')
        .com_contagens()
    )
    if tipo:
        mesas = mesas.filter(jogo__tipo=tipo)
    mesas = list(mesas)
    eventos = EventoLoja.objects.filter(loja=loja).no_intervalo(agora, fim_da_janela)

    # Os ocupantes da semana inteira, numa busca só, de todos os tipos de jogo:
    # o filtro muda o que aparece, não quem ocupa a loja.
    lista = ocupantes(loja, agora, max(m.fim for m in mesas)) if mesas else []
    com_lugar = _mesas_com_lugar(usuario, mesas)

    itens = []
    for m in mesas:
        estado = _estado(m, lista, agora)
        entrando = m.pk not in com_lugar and _da_para_entrar(m, estado, agora)
        itens.append(ItemDaAgenda(m.inicio, m.fim, mesa=m, estado=estado, custo=m.custo_por_pessoa(entrando)))
    itens += [ItemDaAgenda(e.inicio, e.fim, evento=e) for e in eventos]
    # Mesmo horário: o evento da loja vem antes das mesas.
    itens.sort(key=lambda i: (i.inicio, i.evento is None))

    dias = {}
    for item in itens:
        # O que começou ontem e ainda acontece aparece em "hoje".
        dia = max(timezone.localdate(item.inicio), hoje)
        dias.setdefault(dia, []).append(item)
    expediente = Expediente.da_loja(loja, hoje, hoje + timedelta(days=DIAS_DA_AGENDA))
    avisos = {dia: expediente.dia(dia).avisos for dia in _dias(hoje, DIAS_DA_AGENDA)}
    com_algo = sorted(dias.keys() | {dia for dia, do_dia in avisos.items() if do_dia})
    return [DiaDaAgenda(dia, tuple(dias.get(dia, ())), avisos.get(dia, ())) for dia in com_algo]


def mesas_que_precisam_de_gente(loja, agora=None):
    """As mesas da agenda com menos da metade das vagas ocupadas, para a loja divulgar (combinado em 2026-12-27).

    Com 1 de 3, precisa; com 2 de 4, não. Quem organiza não ocupa vaga. Fica de
    fora a mesa em que ninguém consegue entrar agora: loja cheia ou já começou.
    """
    return [
        item for dia in agenda_da_loja(loja, agora=agora) for item in dia.itens
        if item.mesa and item.estado.situacao == Situacao.VAGAS
        and 2 * (item.mesa.vagas - item.mesa.vagas_restantes) < item.mesa.vagas
    ]


def _dias(hoje, quantos):
    """Hoje e os `quantos` dias seguintes."""
    return [hoje + timedelta(days=n) for n in range(quantos + 1)]


def _mesas_com_lugar(usuario, mesas):
    """As mesas da lista que a pessoa organiza ou em que tem lugar (pks). Quem espera ainda está de fora."""
    if usuario is None or not usuario.is_authenticated:
        return set()
    confirmadas = Inscricao.objects.filter(usuario=usuario, status=Inscricao.Status.CONFIRMADO, mesa__in=mesas)
    return {m.pk for m in mesas if m.organizador_id == usuario.pk} | set(confirmadas.values_list('mesa_id', flat=True))


def _da_para_entrar(mesa, estado, agora):
    """Com vaga, até o início. Sem vaga, pela lista de espera, até a trava (30 min antes)."""
    return estado.situacao == Situacao.VAGAS or (estado.aceita_inscricao and not mesa.travada(agora))


def _hora(momento):
    return timezone.localtime(momento).strftime('%H:%M')


def _data_hora(momento):
    return timezone.localtime(momento).strftime('em %d/%m às %H:%M')


def _listar(lista):
    return '; '.join(str(o) for o in lista)


def _lugares(n):
    return '1 lugar' if n == 1 else f'{n} lugares'


# --- Participação: criar e cancelar mesa, entrar, sair e lista de espera (M3) ---
#
# Todas rodam numa transação e travam a linha da Loja (select_for_update): o
# recurso disputado são os lugares da loja, e duas pessoas pegando o último
# lugar ao mesmo tempo não podem passar as duas. No SQLite isso não tem
# efeito; no PostgreSQL de produção, a segunda espera a primeira terminar.

def _travar_loja(loja):
    return Loja.objects.select_for_update().get(pk=loja.pk)


def lugares_livres(loja, inicio, fim):
    """Lugares da loja que sobram no pior momento de [inicio, fim)."""
    return loja.lugares - ocupacao_maxima(loja, inicio, fim)


def fora_do_horario(loja, inicio, fim):
    """Por que a loja não recebe uma mesa em [inicio, fim), ou '' se está aberta."""
    expediente = Expediente.da_loja(loja, timezone.localdate(inicio), timezone.localdate(fim))
    return expediente.por_que_nao_cabe(inicio, fim)


def conflito_de_horario(usuario, inicio, fim, excluir_mesa=None):
    """A mesa aberta em que a pessoa já está nesse horário, ou None.

    "Estar" é organizar, estar confirmada ou na lista de espera, em qualquer
    loja: uma pessoa ocupa um lugar só por horário (decisão de 2026-12-04).
    Intervalos semiabertos: 19h–21h e 21h–23h não se cruzam.
    """
    mesas = (
        Mesa.objects.abertas()
        .no_intervalo(inicio, fim)
        .filter(Q(organizador=usuario) | Q(inscricoes__usuario=usuario, inscricoes__status__in=ATIVAS))
        .select_related('loja')
        .distinct()
    )
    if excluir_mesa is not None:
        mesas = mesas.exclude(pk=excluir_mesa.pk)
    return mesas.first()


def _recusar_conflito(outra, quem='Você'):
    raise OperacaoRecusada(
        f'{quem} já está na mesa "{outra}" nesse horário ({_dia_e_horario(outra)}).',
        code='conflito_de_horario',
    )


MESAS_DE_QUEM_E_NOVO = 2
LIMITE_DE_QUEM_E_NOVO = (
    f'Você já tem {MESAS_DE_QUEM_E_NOVO} mesas marcadas. Depois que a primeira acontecer, dá para marcar mais.'
)


def mesas_marcadas(usuario, agora=None):
    """As mesas abertas que a pessoa organiza e que ainda não acabaram, em qualquer loja."""
    return Mesa.objects.abertas().filter(organizador=usuario, fim__gt=agora or timezone.now())


def no_limite_de_quem_e_novo(usuario, loja, agora=None):
    """Quem ainda não organizou uma mesa que aconteceu tem até 2 marcadas (2026-12-27).

    Assim ninguém segura lugares em vários dias sem nunca ter aparecido. A mesa
    "aconteceu" quando acabou e teve check-in: daí em diante, não há limite. A
    que passou sem check-in, ou foi cancelada, deixa de contar entre as marcadas,
    mas não tira o limite. A equipe da loja não tem limite nela.
    """
    agora = agora or timezone.now()
    if mesas_marcadas(usuario, agora).count() < MESAS_DE_QUEM_E_NOVO or loja.e_da_equipe(usuario):
        return False
    return not Mesa.objects.abertas().filter(
        organizador=usuario, fim__lte=agora, inscricoes__checkin_em__isnull=False,
    ).exists()


@transaction.atomic
def criar_mesa(*, organizador, loja, jogo, titulo, inicio, fim, vagas,
               nivel=Mesa.Nivel.TODOS, descricao='', leva_o_jogo=False, celular='', agora=None):
    """Cria e publica a mesa (sem aprovação da loja, decisão de 2026-12-22).

    Precisa começar no futuro, até 30 dias à frente, e caber inteira no
    horário da loja; quem organiza não pode estar em outra mesa no horário; e a loja precisa ter 1 lugar livre, o de
    quem organiza. As vagas podem passar dos lugares livres: a mesa só não
    lota, e quem entrar depois vai para a espera (nota 10). O formulário avisa.

    Quem organiza precisa ter celular, para a loja falar com ele (2026-12-27). O
    `celular` é o que veio no formulário, já normalizado: só fica guardado se a
    mesa for criada. Quem é novo tem um limite (no_limite_de_quem_e_novo).
    """
    agora = agora or timezone.now()
    loja = _travar_loja(loja)
    if inicio <= agora:
        raise OperacaoRecusada('A mesa precisa começar no futuro.', code='no_passado')
    if inicio > agora + ANTECEDENCIA_MAXIMA:
        raise OperacaoRecusada('Dá para marcar mesas até 30 dias à frente.', code='longe_demais')
    if not (celular or organizador.celular):
        raise OperacaoRecusada('Escreva o seu celular.', code='sem_celular')
    if no_limite_de_quem_e_novo(organizador, loja, agora):
        raise OperacaoRecusada(LIMITE_DE_QUEM_E_NOVO, code='limite_de_quem_e_novo')

    if jogo.pk is None:  # "Eu levo o jogo", com um nome novo. Se a mesa for recusada, ele some junto.
        jogo = guardar_jogo(jogo)
    mesa = Mesa(
        loja=loja, jogo=jogo, leva_o_jogo=leva_o_jogo, organizador=organizador, titulo=titulo, descricao=descricao,
        inicio=inicio, fim=fim, vagas=vagas, nivel=nivel,
    )
    mesa.full_clean()  # regras de uma linha só: vagas + 1 ≤ lugares, fim depois do início

    if motivo := fora_do_horario(loja, inicio, fim):
        raise OperacaoRecusada(motivo, code='loja_fechada')
    if outra := conflito_de_horario(organizador, inicio, fim):
        _recusar_conflito(outra)
    if lugares_livres(loja, inicio, fim) < 1:
        raise OperacaoRecusada(
            'A loja está cheia nesse horário. Escolha outro dia ou horário.', code='loja_cheia',
        )
    mesa.save()
    if celular:
        organizador.celular, organizador.celular_respondido = celular, True
        organizador.save(update_fields=['celular', 'celular_respondido'])
    return mesa


def da_para_falar_com_quem_organiza(mesa, usuario, agora=None):
    """A equipe da loja chama quem organiza enquanto a mesa está marcada, e só até ela acabar.

    Mesa cancelada pela loja tem a sua lista (mesas_para_avisar). A política de
    privacidade promete exatamente isso: se a regra mudar, o texto muda junto.
    """
    return bool(
        mesa.status == Mesa.Status.ABERTA and not mesa.encerrada(agora)
        and mesa.organizador.celular and mesa.organizador_id != usuario.pk
        and mesa.loja.e_da_equipe(usuario)
    )


@transaction.atomic
def cancelar_mesa(mesa, usuario, agora=None):
    """Quem organiza cancela a mesa até o início; a equipe da loja, também depois.

    Depois do início, só enquanto ninguém fez check-in e a mesa não acabou: a
    loja pode perceber o imprevisto depois da hora (2026-12-25).

    As inscrições ficam como histórico. Os lugares liberados na loja sobem a
    lista de espera das outras mesas do horário. A mesa guarda se foi a loja,
    para quem organiza saber, e quem ativou os avisos recebe um (avisos.py).
    """
    agora = agora or timezone.now()
    _travar_loja(mesa.loja)
    mesa = Mesa.objects.select_related('loja').get(pk=mesa.pk)
    if not mesa.e_cuidada_por(usuario):
        raise OperacaoRecusada('Só quem organiza e a equipe da loja podem cancelar a mesa.', code='sem_permissao')
    if mesa.status == Mesa.Status.CANCELADA:
        raise OperacaoRecusada('Esta mesa já foi cancelada.', code='cancelada')
    if not _da_para_cancelar(mesa, mesa.loja.e_da_equipe(usuario), agora):
        raise OperacaoRecusada('A mesa já começou: não dá mais para cancelar.', code='comecou')
    mesa.status = Mesa.Status.CANCELADA
    mesa.cancelada_pela_loja = mesa.organizador_id != usuario.pk
    mesa.save(update_fields=['status', 'cancelada_pela_loja'])
    avisos.mesas_canceladas([mesa], usuario)
    promover_espera(mesa.loja, mesa.inicio, mesa.fim, agora=agora)
    return mesa


def _da_para_cancelar(mesa, equipe, agora):
    """Mesa aberta: até o início. Depois, só a equipe, se ninguém fez check-in e ela não acabou."""
    if agora < mesa.inicio:
        return True
    return equipe and agora < mesa.fim and not mesa.inscricoes.filter(checkin_em__isnull=False).exists()


@transaction.atomic
def entrar_na_mesa(mesa, usuario, agora=None, origem=''):
    """A pessoa entra: confirmada, se couber; senão, na lista de espera.

    - Até o início. Quem organiza não se inscreve na própria mesa, e ninguém
      entra se já estiver em outra mesa no mesmo horário.
    - Cabe = a mesa tem vaga e a loja tem lugar no horário (a mesma conta das
      "vagas disponíveis" da página).
    - Não cabe: lista de espera, no fim da fila. Depois da trava (30 min
      antes), a espera está congelada: sem lugar, a entrada é recusada.
    - Quem saiu e volta reaproveita a inscrição e vai para o fim da fila.
    - `origem` (Inscricao.Origem): por onde a pessoa chegou. Sem saber, fica a da vez anterior.
    """
    agora = agora or timezone.now()
    _travar_loja(mesa.loja)
    mesa = Mesa.objects.select_related('loja').get(pk=mesa.pk)
    if mesa.status == Mesa.Status.CANCELADA:
        raise OperacaoRecusada('Esta mesa foi cancelada.', code='cancelada')
    if agora >= mesa.inicio:
        raise OperacaoRecusada('A mesa já começou: não dá mais para entrar.', code='comecou')
    if mesa.organizador_id == usuario.pk:
        raise OperacaoRecusada('Você organiza esta mesa: o seu lugar já está garantido.', code='organizador')

    inscricao = Inscricao.objects.filter(mesa=mesa, usuario=usuario).first()
    if inscricao and inscricao.status == Inscricao.Status.CONFIRMADO:
        raise OperacaoRecusada('Você já está nesta mesa.', code='ja_inscrito')
    if inscricao and inscricao.status == Inscricao.Status.ESPERA:
        raise OperacaoRecusada('Você já está na lista de espera desta mesa.', code='ja_inscrito')
    if outra := conflito_de_horario(usuario, mesa.inicio, mesa.fim, excluir_mesa=mesa):
        _recusar_conflito(outra)

    # Se sobrou lugar para quem já esperava, ele vem primeiro: ninguém fura a fila.
    promover_espera(mesa.loja, mesa.inicio, mesa.fim, agora=agora)
    if _cabe(mesa):
        status = Inscricao.Status.CONFIRMADO
    elif not mesa.travada(agora):
        status = Inscricao.Status.ESPERA
    else:
        raise OperacaoRecusada(ESPERA_FECHADA, code='espera_fechada')

    if inscricao is None:
        return Inscricao.objects.create(mesa=mesa, usuario=usuario, status=status, entrou_em=agora, origem=origem)
    inscricao.status, inscricao.entrou_em, inscricao.checkin_em = status, agora, None
    inscricao.origem = origem or inscricao.origem
    inscricao.save(update_fields=['status', 'entrou_em', 'checkin_em', 'origem'])
    return inscricao


@transaction.atomic
def sair_da_mesa(mesa, usuario, agora=None):
    """A pessoa sai da mesa ou da lista de espera.

    Da espera, a qualquer momento. Confirmada, só até a trava: às 18h29 de uma
    mesa das 19h dá para sair; às 18h30, não. Depois do check-in, também não:
    a pessoa já está na loja (check-in às 17h45 → às 18h já não sai). Quem sai
    libera o lugar, e a lista de espera sobe.
    """
    agora = agora or timezone.now()
    _travar_loja(mesa.loja)
    inscricao = (
        Inscricao.objects.select_related('mesa__loja')
        .filter(mesa=mesa, usuario=usuario, status__in=ATIVAS).first()
    )
    if inscricao is None:
        raise OperacaoRecusada('Você não está nesta mesa.', code='nao_inscrito')
    mesa = inscricao.mesa
    confirmado = inscricao.status == Inscricao.Status.CONFIRMADO
    if confirmado and inscricao.checkin_em:
        raise OperacaoRecusada(SAIDA_DEPOIS_DO_CHECKIN, code='checkin_feito')
    if confirmado and mesa.travada(agora):
        raise OperacaoRecusada(SAIDA_FECHADA, code='travada')
    inscricao.status = Inscricao.Status.CANCELADO
    inscricao.save(update_fields=['status'])
    if confirmado:
        promover_espera(mesa.loja, mesa.inicio, mesa.fim, agora=agora)
    return inscricao


def promover_espera(loja, inicio, fim=None, agora=None):
    """Confirma quem estava na espera e agora cabe. Devolve as inscrições promovidas.

    Percorre, por ordem de chegada (`entrou_em`), a espera de todas as mesas
    da loja que cruzam [inicio, fim) e ainda não travaram. Cobre a fila da
    própria mesa e a de outras que esperavam lugar na loja. Ex.: a loja
    lotou; Ana espera na Tormenta (com vaga) desde 10h e Beto no D&D (lotado)
    desde 9h. Um lugar abre: Beto só sobe se o D&D também tiver vaga; senão,
    sobe a Ana.

    Chame dentro de uma transação que já travou a loja.
    """
    agora = agora or timezone.now()
    na_fila = (
        Inscricao.objects.select_related('mesa__loja', 'mesa__jogo')
        .filter(
            status=Inscricao.Status.ESPERA,
            mesa__loja=loja,
            mesa__status=Mesa.Status.ABERTA,
            mesa__inicio__gt=agora + TRAVA_SAIDA,  # travada = espera congelada
            mesa__fim__gt=inicio,
        )
        .order_by('entrou_em', 'pk')
    )
    if fim is not None:
        na_fila = na_fila.filter(mesa__inicio__lt=fim)

    promovidas = []
    for inscricao in na_fila:
        if _cabe(inscricao.mesa):
            inscricao.status = Inscricao.Status.CONFIRMADO
            inscricao.save(update_fields=['status'])
            promovidas.append(inscricao)
    avisos.ganharam_a_vaga(promovidas)
    return promovidas


def _cabe(mesa):
    """Mais uma pessoa confirmada cabe? A mesa tem vaga e a loja tem lugar no horário.

    Conta direto no banco (sem números anotados antes), porque roda no meio
    de mudanças.
    """
    confirmados = mesa.inscricoes.filter(status=Inscricao.Status.CONFIRMADO).count()
    return confirmados < mesa.vagas and lugares_livres(mesa.loja, mesa.inicio, mesa.fim) >= 1


def posicao_na_espera(inscricao):
    """1 para quem chegou primeiro na fila da mesa, 2 para o seguinte..."""
    return Inscricao.objects.filter(
        mesa_id=inscricao.mesa_id, status=Inscricao.Status.ESPERA,
    ).filter(
        Q(entrou_em__lt=inscricao.entrou_em) | Q(entrou_em=inscricao.entrou_em, pk__lt=inscricao.pk)
    ).count() + 1


# --- Check-in (M4) ---
#
# O check-in é a confirmação de presença: o QR code da mesa, lido na loja,
# prova que a pessoa veio. Não é um status da inscrição, é o `checkin_em`.

@transaction.atomic
def fazer_checkin(mesa, usuario, token, agora=None):
    """Confirma a presença de quem tem lugar na mesa. Devolve (inscrição, se é novo).

    - O token precisa ser o do QR desta mesa: o de outra mesa não serve.
    - Só inscrição confirmada. Quem está na lista de espera não faz (a espera
      congelou 30 min antes), e quem organiza também não: o check-in é dos jogadores.
    - Do check-in aberto (30 min antes do início) até o fim. Mesa das 19h às
      23h: às 18h29 ainda não abriu; das 18h30 às 22h59, confirma; às 23h, fechou.
    - Ler o QR de novo não muda nada: devolve o check-in que já existe, mesmo
      depois do fim (a pessoa vê que está registrado).
    """
    agora = agora or timezone.now()
    mesa = Mesa.objects.get(pk=mesa.pk)  # o status de agora, e não o de quando a página abriu
    if not secrets.compare_digest(token, mesa.checkin_token):
        raise OperacaoRecusada('Este QR code não é desta mesa.', code='token_invalido')
    if mesa.status == Mesa.Status.CANCELADA:
        raise OperacaoRecusada('Esta mesa foi cancelada.', code='cancelada')
    if mesa.organizador_id == usuario.pk:
        raise OperacaoRecusada('Você organiza esta mesa: o check-in é dos jogadores.', code='organizador')

    inscricao = (
        Inscricao.objects.select_for_update()
        .filter(mesa=mesa, usuario=usuario, status__in=ATIVAS).first()
    )
    if inscricao is None:
        raise OperacaoRecusada('Você não está nesta mesa.', code='nao_inscrito')
    if inscricao.status == Inscricao.Status.ESPERA:
        raise OperacaoRecusada(CHECKIN_SO_COM_LUGAR, code='espera')
    if inscricao.checkin_em:
        return inscricao, False
    if agora < mesa.checkin_abre_em:
        raise OperacaoRecusada(_quando_abre_o_checkin(mesa, agora), code='cedo')
    if agora >= mesa.fim:
        raise OperacaoRecusada('Esta mesa já acabou: o check-in fecha no fim da mesa.', code='encerrada')

    inscricao.checkin_em = agora
    inscricao.save(update_fields=['checkin_em'])
    return inscricao, True


def _quando_abre_o_checkin(mesa, agora):
    """"O check-in abre às 18h30." (com o dia, se não for hoje)."""
    abre = mesa.checkin_abre_em
    if timezone.localdate(abre) == timezone.localdate(agora):
        return f'O check-in abre às {formatos.hora(abre)}.'
    return f'O check-in abre no dia {timezone.localtime(abre):%d/%m}, às {formatos.hora(abre)}.'


class Acao(StrEnum):
    """O botão que a pessoa vê na página da mesa."""

    ENTRAR = 'entrar'            # "Entrar na mesa"
    ESPERA = 'espera'            # "Entrar na lista de espera"
    SAIR = 'sair'                # "Sair da mesa" (pede confirmação)
    SAIR_DA_ESPERA = 'sair_da_espera'


@dataclass(frozen=True)
class Participacao:
    """O lugar de uma pessoa na mesa e o que ela pode fazer agora."""

    papel: str = ''              # 'organizador', 'confirmado', 'espera' ou '' (fora da mesa)
    posicao: int | None = None   # na lista de espera: 1 = a próxima a entrar
    espera_fechada: bool = False # na lista de espera, depois da trava: ninguém mais entra por ela
    acao: Acao | None = None     # o botão; None = nenhum
    aviso: str = ''              # por que não há botão, quando falta um
    pode_cancelar: bool = False  # quem organiza, até o início; a equipe, até alguém fazer check-in
    checkin_em: datetime | None = None  # confirmada e com a presença confirmada
    checkin_aberto: bool = False        # a janela do check-in está aberta agora
    pode_mostrar_qr: bool = False       # só a equipe da loja, até o fim da mesa
    ve_chegadas: bool = False           # quem já chegou, ao vivo, com o check-in aberto (Mesa.acompanhada_por)

    @property
    def tem_lugar(self):
        """Organiza ou está confirmada: já divide a conta da mesa."""
        return self.papel in ('organizador', 'confirmado')

    @property
    def pode_entrar(self):
        """Está de fora e ainda pode ter lugar: pelo botão, ou por já estar na lista de espera."""
        return self.acao in (Acao.ENTRAR, Acao.ESPERA) or (self.acao == Acao.SAIR_DA_ESPERA and not self.espera_fechada)


def participacao_na_mesa(mesa, usuario, estado, agora=None):
    """O que a página da mesa mostra para esta pessoa (anônima também).

    Segue as mesmas regras do entrar_na_mesa e do sair_da_mesa, para a página
    não oferecer um botão que vai ser recusado:
    - fora da mesa: "Entrar" com vaga; sem vaga, a lista de espera até a trava
      (30 min antes) e, depois dela, o aviso de que a espera fechou;
    - confirmada: "Sair" até a trava; depois, o aviso de que a saída fechou;
    - na espera: sair a qualquer momento antes do início (depois da trava ela já
      não anda, mas ainda prende a pessoa neste horário);
    - depois do check-in, a pessoa já está na loja: o "Sair" some;
    - quem organiza: cancelar até o início; a equipe da loja, também depois,
      enquanto ninguém fez check-in;
    - só a equipe da loja: o botão do QR, até o fim da mesa;
    - quem tem lugar, quem organiza e a equipe da loja: quem já chegou, com o
      check-in aberto.
    """
    agora = agora or timezone.now()
    participacao = _participacao(mesa, usuario, estado, agora)
    if mesa.status != Mesa.Status.ABERTA or mesa.encerrada(agora):
        return participacao
    equipe = mesa.loja.e_da_equipe(usuario)
    cuida = equipe or participacao.papel == 'organizador'
    checkin_aberto = mesa.checkin_aberto(agora)
    return replace(
        participacao,
        checkin_aberto=checkin_aberto,
        pode_mostrar_qr=equipe,
        ve_chegadas=checkin_aberto and (equipe or participacao.tem_lugar),
        pode_cancelar=cuida and _da_para_cancelar(mesa, equipe, agora),
    )


def _participacao(mesa, usuario, estado, agora):
    antes_do_inicio = estado.aceita_inscricao  # aberta e ainda não começou
    travada = mesa.travada(agora)

    if usuario.is_authenticated and mesa.organizador_id == usuario.pk:
        return Participacao(papel='organizador')

    inscricao = None
    if usuario.is_authenticated:
        inscricao = mesa.inscricoes.filter(usuario=usuario, status__in=ATIVAS).first()

    if inscricao and inscricao.status == Inscricao.Status.CONFIRMADO:
        confirmada = {'papel': 'confirmado', 'checkin_em': inscricao.checkin_em}
        if inscricao.checkin_em or not antes_do_inicio:
            return Participacao(**confirmada)
        if travada:
            return Participacao(**confirmada, aviso=SAIDA_FECHADA)
        return Participacao(**confirmada, acao=Acao.SAIR)

    if inscricao:  # na lista de espera
        return Participacao(
            papel='espera', posicao=posicao_na_espera(inscricao), espera_fechada=travada,
            acao=Acao.SAIR_DA_ESPERA if antes_do_inicio else None,
        )

    if not antes_do_inicio:
        return Participacao()
    if estado.situacao == Situacao.VAGAS:
        return Participacao(acao=Acao.ENTRAR)
    if travada:
        return Participacao(aviso=ESPERA_FECHADA)
    return Participacao(acao=Acao.ESPERA)


@dataclass(frozen=True)
class MinhaMesa:
    """Uma mesa na página "Minhas mesas", com o lugar da pessoa nela."""

    mesa: Mesa
    papel: str                  # 'organizador', 'confirmado' ou 'espera'
    posicao: int | None = None  # na lista de espera
    espera_fechada: bool = False        # na lista de espera, depois da trava
    checkin_em: datetime | None = None  # confirmada: quando fez check-in (None = sem check-in)

    @property
    def custo(self):
        """Quanto a pessoa paga agora. Na lista de espera, o que vai pagar se entrar."""
        espera_aberta = self.papel == 'espera' and not self.espera_fechada and self.mesa.status == Mesa.Status.ABERTA
        return self.mesa.custo_por_pessoa(entrando=espera_aberta)


def mesas_da_pessoa(usuario, agora=None, passadas_max=20):
    """As mesas da pessoa: (próximas, canceladas, passadas).

    - Próximas: as que ainda não acabaram, em que ela organiza, joga ou
      espera, da mais cedo para a mais tarde.
    - Canceladas: as próximas que não vão acontecer. O site não manda avisos, e
      é aqui que a pessoa fica sabendo; somem quando passa o horário da mesa.
      Quem cancelou a própria mesa já sabe: para ela, some na hora.
    - Passadas: as que acabaram e ela organizou ou tinha lugar (quem só esperou
      não jogou), da mais recente para a mais antiga, até `passadas_max`. A
      página diz "Você jogou" só com check-in; sem ele, "Sem check-in".
    """
    agora = agora or timezone.now()
    mesas = Mesa.objects.select_related('loja', 'jogo', 'organizador').com_contagens()  # o preço conta quem está nela
    organizadas = mesas.filter(organizador=usuario)
    inscricoes = Inscricao.objects.filter(usuario=usuario, status__in=ATIVAS).prefetch_related(Prefetch('mesa', mesas))

    proximas = [MinhaMesa(mesa, 'organizador') for mesa in organizadas.filter(fim__gt=agora)]
    for inscricao in inscricoes.filter(mesa__fim__gt=agora):
        espera = inscricao.status == Inscricao.Status.ESPERA
        proximas.append(MinhaMesa(
            inscricao.mesa, 'espera' if espera else 'confirmado',
            posicao_na_espera(inscricao) if espera else None,
            espera_fechada=espera and inscricao.mesa.travada(agora), checkin_em=inscricao.checkin_em,
        ))
    proximas.sort(key=lambda item: item.mesa.inicio)
    canceladas = [item for item in proximas if item.mesa.status == Mesa.Status.CANCELADA
                  and (item.papel != 'organizador' or item.mesa.cancelada_pela_loja)]
    proximas = [item for item in proximas if item.mesa.status == Mesa.Status.ABERTA]

    abertas_que_acabaram = {'fim__lte': agora, 'status': Mesa.Status.ABERTA}
    passadas = [MinhaMesa(mesa, 'organizador') for mesa in organizadas.filter(**abertas_que_acabaram)]
    passadas += [
        MinhaMesa(inscricao.mesa, 'confirmado', checkin_em=inscricao.checkin_em)
        for inscricao in inscricoes.filter(
            status=Inscricao.Status.CONFIRMADO,
            **{f'mesa__{campo}': valor for campo, valor in abertas_que_acabaram.items()},
        )
    ]
    passadas.sort(key=lambda item: item.mesa.inicio, reverse=True)
    return proximas, canceladas, passadas[:passadas_max]


@dataclass(frozen=True)
class JogoJogado:
    """Um jogo na página "Meus jogos", com as mesas dele, da mais recente para a mais antiga."""

    jogo: Jogo
    mesas: tuple

    @property
    def vezes(self):
        return len(self.mesas)

    @property
    def ultima(self):
        return self.mesas[0]


def jogos_da_pessoa(usuario, agora=None):
    """O histórico: os jogos que a pessoa jogou, do mais jogado para o menos (2026-12-27).

    Contam as mesas que acabaram e em que ela esteve de fato: com o check-in dela
    ou, se organizou, com o de pelo menos um jogador (a mesa aconteceu). No
    empate, vem antes o jogo da mesa mais recente. Só a própria pessoa vê.
    """
    checkins = Inscricao.objects.filter(mesa=OuterRef('pk'), status=Inscricao.Status.CONFIRMADO, checkin_em__isnull=False)
    mesas = (
        Mesa.objects.abertas().filter(fim__lte=agora or timezone.now())
        .filter(Exists(checkins.filter(usuario=usuario)) | Q(Exists(checkins), organizador=usuario))
        .select_related('jogo', 'loja').order_by('-inicio', '-pk')
    )
    por_jogo = {}
    for mesa in mesas:
        por_jogo.setdefault(mesa.jogo, []).append(mesa)
    # A ordenação mantém a ordem de quem empata: a da mesa mais recente.
    return sorted((JogoJogado(jogo, tuple(dele)) for jogo, dele in por_jogo.items()), key=lambda item: -item.vezes)


def _dia_e_horario(mesa):
    inicio, fim = timezone.localtime(mesa.inicio), timezone.localtime(mesa.fim)
    return f'{inicio:%d/%m}, {formatos.hora(inicio)}–{formatos.hora(fim)}'


@transaction.atomic
def liberar_lugares(loja, inicio, fim=None, agora=None):
    """A loja ganhou lugares (no admin): a lista de espera do horário sobe.

    Vale para mais lugares na loja, evento apagado, com menos lugares ou em
    outro horário. Sem `fim`: de `inicio` em diante.
    """
    agora = agora or timezone.now()
    loja = _travar_loja(loja)
    return promover_espera(loja, max(inicio, agora), fim, agora=agora)


# --- Área da loja: fechar datas, mudar a semana e cancelar várias mesas (2026-12-25) ---

@dataclass(frozen=True)
class MesaDoDia:
    """Uma mesa nas telas da equipe, com quantas pessoas ela reúne e se ainda dá para cancelar."""

    mesa: Mesa
    pessoas: int       # quem organiza e os confirmados
    cancelavel: bool   # não começou, ou começou e ninguém fez check-in


def mesas_da_loja(loja, de, ate, agora=None):
    """As mesas abertas que começam entre as duas datas (inclusive) e ainda não acabaram."""
    agora = agora or timezone.now()
    comeco = timezone.make_aware(datetime.combine(de, time.min))
    fim = timezone.make_aware(datetime.combine(ate + timedelta(days=1), time.min))
    mesas = (
        Mesa.objects.abertas()
        .filter(loja=loja, inicio__gte=comeco, inicio__lt=fim, fim__gt=agora)
        .select_related('jogo', 'organizador').com_contagens()
        .annotate(n_checkins=Count('inscricoes', filter=Q(inscricoes__checkin_em__isnull=False)))
        .order_by('inicio', 'pk')
    )
    return [MesaDoDia(m, 1 + m.n_confirmados, agora < m.inicio or not m.n_checkins) for m in mesas]


def mesas_atingidas(diferente, agora=None):
    """As mesas que não cabem mais se a loja mudar aquela data (`diferente` ainda não gravada)."""
    return [
        item for item in mesas_da_loja(diferente.loja, diferente.de, diferente.ate, agora=agora)
        if diferente.atinge(item.mesa)
    ]


def _exigir_equipe(loja, usuario):
    if not loja.e_da_equipe(usuario):
        raise OperacaoRecusada('Só a equipe da loja pode fazer isso.', code='sem_permissao')


@transaction.atomic
def cancelar_mesas(loja, pks, usuario, motivo='', agora=None):
    """A equipe cancela várias mesas de uma vez. Devolve as que foram canceladas agora.

    Cancela todas e só depois sobe a lista de espera: uma por uma, a fila subiria
    para uma mesa que seria cancelada em seguida. A que outra pessoa já cancelou
    não atrapalha. Se alguma não dá mais (alguém fez check-in), não cancela nenhuma.
    """
    agora = agora or timezone.now()
    _exigir_equipe(loja, usuario)
    loja = _travar_loja(loja)
    mesas = list(Mesa.objects.abertas().filter(loja=loja, pk__in=pks).select_related('jogo').order_by('inicio', 'pk'))
    presas = [mesa.titulo_com_jogo for mesa in mesas if not _da_para_cancelar(mesa, True, agora)]
    if presas:
        raise OperacaoRecusada(
            f'Não dá mais para cancelar: {"; ".join(presas)}. A mesa já acabou ou alguém fez check-in. '
            'Nenhuma mesa foi cancelada.', code='comecou',
        )
    for mesa in mesas:
        mesa.status = Mesa.Status.CANCELADA
        mesa.cancelada_pela_loja = True
        mesa.motivo_do_cancelamento = motivo
    Mesa.objects.bulk_update(mesas, ['status', 'cancelada_pela_loja', 'motivo_do_cancelamento'])
    if mesas:
        avisos.mesas_canceladas(mesas, usuario)
        promover_espera(loja, min(m.inicio for m in mesas), max(m.fim for m in mesas), agora=agora)
    return mesas


@transaction.atomic
def mudar_data(diferente, usuario, cancelar=(), vistas=(), agora=None):
    """Fecha ou muda o horário de uma data e, junto, cancela as mesas escolhidas. Devolve as canceladas.

    `vistas` são as mesas que a tela mostrou; `cancelar`, as que ficaram marcadas.
    Se apareceu outra no meio-tempo, recusa: a equipe precisa vê-la antes. Tudo
    com a loja travada, então ninguém cria mesa entre fechar e cancelar.
    """
    agora = agora or timezone.now()
    loja = diferente.loja
    _exigir_equipe(loja, usuario)
    _travar_loja(loja)
    atingidas = {item.mesa.pk for item in mesas_atingidas(diferente, agora=agora)}
    if atingidas - set(vistas):
        raise OperacaoRecusada('Apareceu outra mesa nesse horário. Confira a lista e confirme de novo.', code='mesa_nova')
    diferente.full_clean()
    # Cancela antes de gravar: se alguma não der, nada muda.
    canceladas = cancelar_mesas(loja, atingidas & set(cancelar), usuario, motivo=diferente.motivo, agora=agora)
    diferente.save()
    return canceladas


@transaction.atomic
def remover_data(diferente, usuario, agora=None):
    """A data volta à semana normal. Devolve as mesas que ficaram fora do horário (elas continuam).

    Acontece ao tirar um "aberta até as 23h": a mesa das 20h às 23h já estava
    marcada, e quem decide sobre ela é a equipe.
    """
    loja = diferente.loja
    _exigir_equipe(loja, usuario)
    _travar_loja(loja)
    antes = Expediente.da_loja(loja, diferente.de, diferente.ate)
    depois = Expediente.da_loja(loja, diferente.de, diferente.ate, sem=diferente)
    mesas = [item.mesa for item in mesas_da_loja(loja, diferente.de, diferente.ate, agora=agora)]
    diferente.delete()
    return _ficaram_de_fora(mesas, antes, depois)


@transaction.atomic
def mudar_semana(loja, semana, usuario, agora=None):
    """Troca a semana normal: {0: (abre, fecha), ...}; o dia que falta é fechado. Só o dono.

    Devolve as mesas já marcadas que ficaram fora do horário novo. Elas continuam:
    mudar a semana não cancela nada.
    """
    if not loja.e_dono(usuario):
        raise OperacaoRecusada('Só o dono da loja muda a semana normal.', code='sem_permissao')
    if not semana:
        raise OperacaoRecusada('A loja precisa abrir em pelo menos um dia.', code='semana_vazia')
    agora = agora or timezone.now()
    _travar_loja(loja)
    hoje = timezone.localdate(agora)
    ultimo = timezone.localdate(agora + ANTECEDENCIA_MAXIMA)
    antes = Expediente.da_loja(loja, hoje, ultimo)
    loja.horarios.all().delete()
    HorarioDaSemana.objects.bulk_create(
        HorarioDaSemana(loja=loja, dia=dia, abre=abre, fecha=fecha) for dia, (abre, fecha) in sorted(semana.items())
    )
    depois = Expediente.da_loja(loja, hoje, ultimo)
    return _ficaram_de_fora([item.mesa for item in mesas_da_loja(loja, hoje, ultimo, agora=agora)], antes, depois)


def _ficaram_de_fora(mesas, antes, depois):
    """Só as que cabiam: a mesa que a equipe quis manter num dia fechado não entra na conta de novo."""
    return [m for m in mesas if antes.cabe(m.inicio, m.fim) and not depois.cabe(m.inicio, m.fim)]


@dataclass(frozen=True)
class Faixa:
    """Um pedaço da barra do dia, em % da largura e da altura (texto: o CSS não aceita vírgula)."""

    esquerda: str
    largura: str
    topo: str = '0'
    altura: str = '100'
    evento: bool = False


@dataclass(frozen=True)
class DiaDaEquipe:
    """Um dia na lista da equipe: o horário, as mesas e a barra das horas ocupadas."""

    horario: DiaDaLoja
    mesas: tuple[MesaDoDia, ...]
    eventos: tuple[EventoLoja, ...]
    aberto: tuple[Faixa, ...]    # os pedaços da barra em que a loja abre
    ocupado: tuple[Faixa, ...]   # as mesas e os eventos

    @property
    def data(self):
        return self.horario.data


def dias_da_equipe(loja, quantos=DIAS_DA_AGENDA - 1, agora=None):
    """Hoje e os próximos dias, para a equipe: 4 consultas, para quantos dias forem.

    A barra tem a mesma escala em todos os dias, da hora em que a loja abre mais
    cedo à hora em que fecha mais tarde. Coisas no mesmo horário dividem a altura.
    """
    agora = agora or timezone.now()
    dias = _dias(timezone.localdate(agora), quantos)
    expediente = Expediente.da_loja(loja, dias[0], dias[-1])
    mesas, eventos = {}, {}
    for item in mesas_da_loja(loja, dias[0], dias[-1], agora=agora):
        mesas.setdefault(timezone.localdate(item.mesa.inicio), []).append(item)
    fim = timezone.make_aware(datetime.combine(dias[-1] + timedelta(days=1), time.min))
    for evento in EventoLoja.objects.filter(loja=loja).no_intervalo(agora, fim):
        eventos.setdefault(max(timezone.localdate(evento.inicio), dias[0]), []).append(evento)

    montados = []
    for data in dias:
        ocupado = [(m.mesa.inicio, m.mesa.fim, False) for m in mesas.get(data, ())]
        ocupado += [(e.inicio, e.fim, True) for e in eventos.get(data, ())]
        montados.append((expediente.dia(data), sorted(ocupado)))

    horas = [_hora_do_dia(dia.data, momento) for dia, ocupado in montados if not dia.livre
             for momento in [*(m for abertura in dia.aberturas for m in abertura), *(m for i, f, _ in ocupado for m in (i, f))]]
    escala = (min(horas), max(horas)) if horas else (8, 24)

    return [
        DiaDaEquipe(
            horario=dia, mesas=tuple(mesas.get(dia.data, ())), eventos=tuple(eventos.get(dia.data, ())),
            aberto=tuple(_faixa(dia.data, abre, fecha, escala) for abre, fecha in dia.aberturas),
            ocupado=tuple(_empilhar(dia.data, ocupado, escala)),
        )
        for dia, ocupado in montados
    ]


def _hora_do_dia(data, momento):
    """Quantas horas depois da meia-noite daquele dia: 2h da manhã seguinte é 26."""
    return (momento - timezone.make_aware(datetime.combine(data, time.min))).total_seconds() / 3600


def _faixa(data, inicio, fim, escala, linha=0, linhas=1, evento=False):
    menor, maior = escala
    a, b = (min(max(_hora_do_dia(data, momento), menor), maior) for momento in (inicio, fim))
    return Faixa(
        esquerda=f'{(a - menor) / (maior - menor) * 100:.2f}', largura=f'{(b - a) / (maior - menor) * 100:.2f}',
        topo=f'{linha / linhas * 100:.2f}', altura=f'{100 / linhas:.2f}', evento=evento,
    )


def _empilhar(data, ocupado, escala):
    """Cada item na primeira linha livre. Só divide a altura quem cruza com outro (direto ou em corrente)."""
    grupo, fim_do_grupo = [], None
    for inicio, fim, evento in [*ocupado, (None, None, None)]:  # o último fecha o grupo que ficou aberto
        if grupo and (inicio is None or inicio >= fim_do_grupo):
            linhas = 1 + max(linha for *_, linha in grupo)
            yield from (_faixa(data, i, f, escala, linha, linhas, e) for i, f, e, linha in grupo)
            grupo = []
        if inicio is None:
            return
        usadas = {linha for _, f, _, linha in grupo if f > inicio}
        linha = next(n for n in range(len(grupo) + 1) if n not in usadas)
        fim_do_grupo = max(fim, fim_do_grupo) if grupo else fim
        grupo.append((inicio, fim, evento, linha))


@dataclass(frozen=True)
class DiaAberto:
    """A página de um dia, para a equipe: as mesas para marcar e o que já foi cancelado."""

    horario: DiaDaLoja
    mesas: tuple[MesaDoDia, ...]
    fora_do_horario: frozenset[int]           # pk das mesas que a loja manteve fora do horário
    eventos: tuple[EventoLoja, ...]
    canceladas: tuple[tuple[Mesa, str], ...]  # pela loja, com o nome de quem ia jogar
    diferentes: tuple[DataDiferente, ...]


def dia_da_equipe(loja, data, agora=None):
    agora = agora or timezone.now()
    expediente = Expediente.da_loja(loja, data, data)
    mesas = mesas_da_loja(loja, data, data, agora=agora)
    comeco, fim = (timezone.make_aware(datetime.combine(d, time.min)) for d in (data, data + timedelta(days=1)))
    canceladas = (
        Mesa.objects.filter(loja=loja, inicio__gte=comeco, inicio__lt=fim, fim__gt=agora,
                            status=Mesa.Status.CANCELADA, cancelada_pela_loja=True)
        .select_related('jogo', 'organizador')
        .prefetch_related(Prefetch('inscricoes', to_attr='iam_jogar', queryset=(
            Inscricao.objects.exclude(status=Inscricao.Status.CANCELADO).select_related('usuario').order_by('entrou_em'))))
        .order_by('inicio', 'pk')
    )
    return DiaAberto(
        horario=expediente.dia(data),
        mesas=tuple(mesas),
        fora_do_horario=frozenset(m.mesa.pk for m in mesas if not expediente.cabe(m.mesa.inicio, m.mesa.fim)),
        eventos=tuple(eventos_entre(loja, data, data)),
        canceladas=tuple(
            (mesa, ', '.join(p.nome_publico for p in [mesa.organizador, *(i.usuario for i in mesa.iam_jogar)]))
            for mesa in canceladas
        ),
        diferentes=tuple(d for d in expediente.diferentes if d.de <= data <= d.ate),
    )


def eventos_entre(loja, de, ate):
    """Os eventos da loja que passam por esses dias (inclusive)."""
    comeco, fim = (timezone.make_aware(datetime.combine(d, time.min)) for d in (de, ate + timedelta(days=1)))
    return EventoLoja.objects.filter(loja=loja).no_intervalo(comeco, fim).order_by('inicio')


# --- Eventos da loja: torneios e outros, de um dia ou de toda semana (2026-12-27) ---

@dataclass(frozen=True)
class EventoMarcado:
    """Uma linha da tela de eventos: um evento de um dia, ou todas as semanas que faltam de um que se repete."""

    evento: EventoLoja    # o próximo
    ultimo: EventoLoja
    vezes: int


def eventos_marcados(loja, agora=None):
    """Os eventos que ainda não acabaram, com as semanas do mesmo evento numa linha só."""
    grupos = {}
    for evento in EventoLoja.objects.filter(loja=loja, fim__gt=agora or timezone.now()).order_by('inicio', 'pk'):
        grupos.setdefault(evento.serie or evento.pk, []).append(evento)
    return [EventoMarcado(eventos[0], eventos[-1], len(eventos)) for eventos in grupos.values()]


@transaction.atomic
def marcar_evento(evento, usuario, semanas=1, agora=None):
    """Marca um evento num dia, ou no mesmo dia e horário por `semanas` semanas. Devolve (marcados, datas puladas).

    - Na semana em que a loja não abre nesse horário (feriado, férias), ele é
      pulado. Se é justo na primeira data, recusa e diz por quê.
    - Se numa das semanas ele não cabe na loja, não marca nenhuma.
    """
    agora = agora or timezone.now()
    loja = _travar_loja(evento.loja)
    _exigir_equipe(loja, usuario)
    if evento.inicio <= agora:
        raise OperacaoRecusada('Esse horário já passou.', code='passou')
    if motivo := fora_do_horario(loja, evento.inicio, evento.fim):
        raise OperacaoRecusada(motivo, code='loja_fechada')
    serie = uuid4() if semanas > 1 else None
    marcados, puladas = [], []
    for n in range(semanas):
        outro = EventoLoja(
            loja=loja, titulo=evento.titulo, descricao=evento.descricao, lugares=evento.lugares, serie=serie,
            inicio=evento.inicio + timedelta(weeks=n), fim=evento.fim + timedelta(weeks=n),
        )
        if fora_do_horario(loja, outro.inicio, outro.fim):
            puladas.append(timezone.localdate(outro.inicio))
            continue
        outro.full_clean()
        validar_evento(loja, outro.inicio, outro.fim, outro.lugares, agora=agora)
        marcados.append(outro)
    EventoLoja.objects.bulk_create(marcados)
    return marcados, puladas


@transaction.atomic
def tirar_evento(evento, usuario, todos=False, agora=None):
    """Tira um evento da agenda; com `todos`, as semanas que faltam dele também. Devolve quantos saíram.

    O que já acabou fica: o painel conta as horas em que a loja estava ocupada.
    Os lugares voltam para as mesas, e a lista de espera sobe.
    """
    agora = agora or timezone.now()
    loja = _travar_loja(evento.loja)
    _exigir_equipe(loja, usuario)
    quais = Q(pk=evento.pk)
    if todos and evento.serie:
        quais |= Q(serie=evento.serie)
    eventos = list(EventoLoja.objects.filter(quais, loja=loja, fim__gt=agora))
    EventoLoja.objects.filter(pk__in=[e.pk for e in eventos]).delete()
    for e in eventos:
        if e.lugares:
            liberar_lugares(loja, e.inicio, e.fim, agora=agora)
    return len(eventos)


# --- Avisar quem ia jogar numa mesa que a loja cancelou (2026-12-25) ---

@dataclass(frozen=True)
class PessoaParaAvisar:
    pessoa: object
    papel: str          # "organiza", "na espera" ou "" (tinha lugar)
    avisada: bool

    @property
    def falta(self):
        return bool(self.pessoa.celular) and not self.avisada


@dataclass(frozen=True)
class MesaParaAvisar:
    mesa: Mesa
    pessoas: tuple[PessoaParaAvisar, ...]


def mesas_para_avisar(loja, agora=None):
    """As mesas que a loja cancelou e cujo horário ainda não passou, com quem ia jogar.

    Passado o horário, somem: é também até quando a equipe chega ao celular das pessoas.
    """
    agora = agora or timezone.now()
    mesas = (
        Mesa.objects.filter(loja=loja, status=Mesa.Status.CANCELADA, cancelada_pela_loja=True, fim__gt=agora)
        .select_related('jogo', 'organizador', 'loja')
        .prefetch_related('avisos', Prefetch('inscricoes', to_attr='iam_jogar', queryset=(
            Inscricao.objects.filter(status__in=ATIVAS).select_related('usuario').order_by('status', 'entrou_em'))))
        .order_by('inicio', 'pk')
    )
    lista = []
    for mesa in mesas:
        avisadas = {aviso.usuario_id for aviso in mesa.avisos.all()}
        gente = [(mesa.organizador, 'organiza')]
        gente += [(i.usuario, 'na espera' if i.status == Inscricao.Status.ESPERA else '') for i in mesa.iam_jogar]
        gente.sort(key=lambda item: not item[0].celular)  # quem dá para avisar vem antes
        lista.append(MesaParaAvisar(mesa, tuple(PessoaParaAvisar(p, papel, p.pk in avisadas) for p, papel in gente)))
    return lista


def registrar_aviso(loja, mesa_pk, usuario_pk, equipe, agora=None):
    """A equipe tocou em "Avisar". Devolve (mesa, pessoa), ou None se não há a quem avisar.

    Só vale para quem está na lista de `mesas_para_avisar`: sem isso, a equipe
    chegaria ao celular de qualquer jogador trocando o número no endereço.
    """
    _exigir_equipe(loja, equipe)
    for item in mesas_para_avisar(loja, agora=agora):
        for p in item.pessoas:
            if (item.mesa.pk, p.pessoa.pk) == (mesa_pk, usuario_pk) and p.pessoa.celular:
                AvisoDeCancelamento.objects.get_or_create(mesa=item.mesa, usuario=p.pessoa)
                return item.mesa, p.pessoa
    return None
