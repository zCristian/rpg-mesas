"""Regras de negócio do app mesas.

Regras que olham outras linhas do banco ou o relógio (nota "10 - Modelos de
dados" do vault):

- ocupação da loja: o pico de lugares ocupados num horário (este arquivo);
- capacidade: evento ou redução de lugares só se couber (este arquivo);
- vagas disponíveis e agenda da loja, que as páginas públicas mostram (este arquivo);
- criar e cancelar mesa, entrar e sair, lista de espera (este arquivo, M3);
- check-in, a confirmação de presença pelo QR da mesa (este arquivo, M4);
- os números do painel da loja (este arquivo, M4).

Por que um módulo separado, e não métodos nos modelos ou nas views:
- as views ficam finas: recebem a requisição, chamam um serviço e
  renderizam a resposta (HTML completo ou parcial HTMX);
- a mesma regra serve à view, ao admin, ao comando `seed_demo` e aos testes;
- os testes (em mesas/tests/) chamam estas funções diretamente, sem tela.

Convenção: funções simples que recebem objetos, usam `transaction.atomic()`
quando alteram mais de um registro e levantam uma exceção quando a regra é
violada. As que dependem do relógio recebem `agora=None`.
"""

import math
import secrets
from collections import Counter
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from enum import StrEnum

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Prefetch, Q
from django.utils import timezone

from . import formatos
from .models import JANELA_CHECKIN, TRAVA_SAIDA, EventoLoja, Inscricao, Loja, Mesa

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
    evento: EventoLoja | None = None


@dataclass(frozen=True)
class DiaDaAgenda:
    data: date
    itens: tuple[ItemDaAgenda, ...]


def agenda_da_loja(loja, tipo=None, agora=None):
    """Mesas abertas e eventos da loja, de agora até o fim do 7º dia, por dia.

    - Janela: de `agora` até a meia-noite que fecha o 7º dia depois de hoje
      (terça 15h → até a meia-noite da terça seguinte). O `seed_demo` marca
      mesas de 1 a 7 dias à frente, e todas aparecem.
    - Mesa que já começou e não acabou entra (situação ANDAMENTO), no dia de hoje.
    - Mesa cancelada não entra. Dias sem nada não aparecem.
    - `tipo` ('rpg' ou 'tabuleiro') filtra as mesas pelo jogo; os eventos
      entram sempre, porque valem para a loja toda.
    - Os dias são os do fuso da loja (America/Sao_Paulo): uma mesa às 22h
      fica no dia dela, mesmo sendo 1h do dia seguinte em UTC.
    """
    agora = agora or timezone.now()
    hoje = timezone.localdate(agora)
    fim_da_janela = timezone.make_aware(
        datetime.combine(hoje + timedelta(days=DIAS_DA_AGENDA + 1), time.min)
    )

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

    itens = [ItemDaAgenda(m.inicio, m.fim, mesa=m, estado=_estado(m, lista, agora)) for m in mesas]
    itens += [ItemDaAgenda(e.inicio, e.fim, evento=e) for e in eventos]
    # Mesmo horário: o evento da loja vem antes das mesas.
    itens.sort(key=lambda i: (i.inicio, i.evento is None))

    dias = {}
    for item in itens:
        # O que começou ontem e ainda acontece aparece em "hoje".
        dia = max(timezone.localdate(item.inicio), hoje)
        dias.setdefault(dia, []).append(item)
    return [DiaDaAgenda(dia, tuple(lista_do_dia)) for dia, lista_do_dia in dias.items()]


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
        f'{quem} já está na mesa "{outra}" nesse horário ({_dia_e_horario(outra)}). '
        'Uma pessoa ocupa um lugar só por vez.',
        code='conflito_de_horario',
    )


@transaction.atomic
def criar_mesa(*, organizador, loja, jogo, titulo, inicio, fim, vagas,
               nivel=Mesa.Nivel.TODOS, descricao='', agora=None):
    """Cria e publica a mesa (sem aprovação da loja, decisão de 2026-12-22).

    Precisa começar no futuro, até 30 dias à frente; quem organiza não pode
    estar em outra mesa no horário; e a loja precisa ter 1 lugar livre, o de
    quem organiza. As vagas podem passar dos lugares livres: a mesa só não
    lota, e quem entrar depois vai para a espera (nota 10). O formulário avisa.
    """
    agora = agora or timezone.now()
    loja = _travar_loja(loja)
    if inicio <= agora:
        raise OperacaoRecusada('A mesa precisa começar no futuro.', code='no_passado')
    if inicio > agora + ANTECEDENCIA_MAXIMA:
        raise OperacaoRecusada('Dá para marcar mesas até 30 dias à frente.', code='longe_demais')

    mesa = Mesa(
        loja=loja, jogo=jogo, organizador=organizador, titulo=titulo, descricao=descricao,
        inicio=inicio, fim=fim, vagas=vagas, nivel=nivel,
    )
    mesa.full_clean()  # regras de uma linha só: vagas + 1 ≤ lugares, fim depois do início

    if outra := conflito_de_horario(organizador, inicio, fim):
        _recusar_conflito(outra)
    if lugares_livres(loja, inicio, fim) < 1:
        raise OperacaoRecusada(
            'A loja está cheia nesse horário. Escolha outro dia ou horário.', code='loja_cheia',
        )
    mesa.save()
    return mesa


@transaction.atomic
def cancelar_mesa(mesa, usuario, agora=None):
    """Quem organiza cancela a mesa, até o início.

    As inscrições ficam como histórico. Os lugares liberados na loja sobem a
    lista de espera das outras mesas do horário.
    """
    agora = agora or timezone.now()
    _travar_loja(mesa.loja)
    mesa = Mesa.objects.get(pk=mesa.pk)
    if mesa.organizador_id != usuario.pk:
        raise OperacaoRecusada('Só quem organiza pode cancelar a mesa.', code='sem_permissao')
    if mesa.status == Mesa.Status.CANCELADA:
        raise OperacaoRecusada('Esta mesa já foi cancelada.', code='cancelada')
    if agora >= mesa.inicio:
        raise OperacaoRecusada('A mesa já começou: não dá mais para cancelar.', code='comecou')
    mesa.status = Mesa.Status.CANCELADA
    mesa.save(update_fields=['status'])
    promover_espera(mesa.loja, mesa.inicio, mesa.fim, agora=agora)
    return mesa


@transaction.atomic
def entrar_na_mesa(mesa, usuario, agora=None):
    """A pessoa entra: confirmada, se couber; senão, na lista de espera.

    - Até o início. Quem organiza não se inscreve na própria mesa, e ninguém
      entra se já estiver em outra mesa no mesmo horário.
    - Cabe = a mesa tem vaga e a loja tem lugar no horário (a mesma conta das
      "vagas disponíveis" da página).
    - Não cabe: lista de espera, no fim da fila. Depois da trava (30 min
      antes), a espera está congelada: sem lugar, a entrada é recusada.
    - Quem saiu e volta reaproveita a inscrição e vai para o fim da fila.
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
        return Inscricao.objects.create(mesa=mesa, usuario=usuario, status=status, entrou_em=agora)
    inscricao.status, inscricao.entrou_em, inscricao.checkin_em = status, agora, None
    inscricao.save(update_fields=['status', 'entrou_em', 'checkin_em'])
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
        Inscricao.objects.select_related('mesa__loja')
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
      congelou 30 min antes), e quem organiza também não: é quem mostra o QR.
    - Do check-in aberto (1h30 antes do início) até o fim. Mesa das 19h às
      23h: às 17h29 ainda não abriu; das 17h30 às 22h59, confirma; às 23h, fechou.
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
    """"O check-in abre às 17h30, 1h30 antes do início." (com o dia, se não for hoje)."""
    abre = mesa.checkin_abre_em
    if timezone.localdate(abre) == timezone.localdate(agora):
        return f'O check-in abre às {formatos.hora(abre)}, 1h30 antes do início.'
    return f'O check-in abre no dia {timezone.localtime(abre):%d/%m}, às {formatos.hora(abre)}, 1h30 antes do início.'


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
    acao: Acao | None = None     # o botão; None = nenhum
    aviso: str = ''              # por que não há botão, quando falta um
    pode_cancelar: bool = False  # quem organiza, até o início
    checkin_em: datetime | None = None  # confirmada e com a presença confirmada
    checkin_aberto: bool = False        # a janela do check-in está aberta agora
    pode_mostrar_qr: bool = False       # quem organiza e a equipe da loja, até o fim da mesa


def participacao_na_mesa(mesa, usuario, estado, agora=None):
    """O que a página da mesa mostra para esta pessoa (anônima também).

    Segue as mesmas regras do entrar_na_mesa e do sair_da_mesa, para a página
    não oferecer um botão que vai ser recusado:
    - fora da mesa: "Entrar" com vaga; sem vaga, a lista de espera até a trava
      (30 min antes) e, depois dela, o aviso de que a espera fechou;
    - confirmada: "Sair" até a trava; depois, o aviso de que a saída fechou;
    - na espera: sair a qualquer momento antes do início;
    - quem organiza: cancelar até o início;
    - depois do check-in, a pessoa já está na loja: o "Sair" some;
    - quem organiza e a equipe da loja veem o botão do QR até o fim da mesa.
    """
    agora = agora or timezone.now()
    participacao = _participacao(mesa, usuario, estado, agora)
    if mesa.status != Mesa.Status.ABERTA or mesa.encerrada(agora):
        return participacao
    return replace(
        participacao,
        checkin_aberto=mesa.checkin_aberto(agora),
        pode_mostrar_qr=mesa.pode_mostrar_qr(usuario),
    )


def _participacao(mesa, usuario, estado, agora):
    antes_do_inicio = estado.aceita_inscricao  # aberta e ainda não começou
    travada = mesa.travada(agora)

    if usuario.is_authenticated and mesa.organizador_id == usuario.pk:
        return Participacao(papel='organizador', pode_cancelar=antes_do_inicio)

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
            papel='espera', posicao=posicao_na_espera(inscricao),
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
    checkin_em: datetime | None = None  # confirmada: quando fez check-in (None = sem check-in)


def mesas_da_pessoa(usuario, agora=None, passadas_max=20):
    """As mesas da pessoa: (próximas, passadas).

    - Próximas: as que ainda não acabaram, em que ela organiza, joga ou
      espera, da mais cedo para a mais tarde. Canceladas entram, com o aviso:
      sem notificação (decisão de 2026-12-22), é aqui que a pessoa fica sabendo.
    - Passadas: as que acabaram e ela organizou ou tinha lugar (quem só esperou
      não jogou), da mais recente para a mais antiga, até `passadas_max`. A
      página diz "Você jogou" só com check-in; sem ele, "Sem check-in".
    """
    agora = agora or timezone.now()
    relacionadas = ('loja', 'jogo', 'organizador')
    organizadas = Mesa.objects.filter(organizador=usuario).select_related(*relacionadas)
    inscricoes = (
        Inscricao.objects.filter(usuario=usuario, status__in=ATIVAS)
        .select_related(*(f'mesa__{campo}' for campo in relacionadas))
    )

    proximas = [MinhaMesa(mesa, 'organizador') for mesa in organizadas.filter(fim__gt=agora)]
    for inscricao in inscricoes.filter(mesa__fim__gt=agora):
        espera = inscricao.status == Inscricao.Status.ESPERA
        proximas.append(MinhaMesa(
            inscricao.mesa, 'espera' if espera else 'confirmado',
            posicao_na_espera(inscricao) if espera else None, inscricao.checkin_em,
        ))
    proximas.sort(key=lambda item: item.mesa.inicio)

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
    return proximas, passadas[:passadas_max]


def _dia_e_horario(mesa):
    inicio, fim = timezone.localtime(mesa.inicio), timezone.localtime(mesa.fim)
    return f'{inicio:%d/%m}, {inicio:%H:%M}–{fim:%H:%M}'


@transaction.atomic
def liberar_lugares(loja, inicio, fim=None, agora=None):
    """A loja ganhou lugares (no admin): a lista de espera do horário sobe.

    Vale para mais lugares na loja, evento apagado, com menos lugares ou em
    outro horário. Sem `fim`: de `inicio` em diante.
    """
    agora = agora or timezone.now()
    loja = _travar_loja(loja)
    return promover_espera(loja, max(inicio, agora), fim, agora=agora)


# --- Painel da loja (M4) ---
#
# Tudo calculado na hora, a partir das mesas e inscrições (nota 10): não há
# contador guardado para ficar desatualizado. As contas (decisão de 2026-12-22):
# - mesa realizada: acabou e teve pelo menos 1 check-in;
# - horas de mesa: a duração das realizadas (Ordem das 20h às 23h30 = 3h30);
# - presença: check-ins ÷ quem tinha lugar, nas mesas que acabaram, sem as
#   canceladas e sem quem organiza (4 com lugar, 1 faltou = 75%);
# - pessoas: quem fez check-in e quem organizou as realizadas, uma vez cada;
# - pela 1ª vez: a primeira mesa da pessoa na loja, pelo app, foi no período.

PERIODO_DO_PAINEL = timedelta(days=7)
JANELA_DOS_MAIS_CHEIOS = timedelta(days=28)


@dataclass(frozen=True)
class MesaDoPainel:
    mesa: Mesa
    com_lugar: int        # inscritos confirmados
    vieram: int           # fizeram check-in
    presentes: frozenset  # ids de quem esteve: quem fez check-in e, se alguém veio, quem organiza

    @property
    def realizada(self):
        """Teve pelo menos um check-in (vale para as mesas que já acabaram)."""
        return self.vieram > 0


@dataclass(frozen=True)
class NumerosDoPeriodo:
    """Os números das mesas que acabaram num período."""

    realizadas: int
    horas: timedelta
    valor: Decimal | None         # em R$, conforme a cobrança da loja; None no "só consumo"
    entradas: int                 # cobrança por entrada: uma por pessoa por dia
    horas_de_pessoas: timedelta   # só consumo: o tempo de cada pessoa nas mesas, somado
    vieram: int
    com_lugar: int
    pessoas: int
    novas: int

    @property
    def presenca(self):
        """Em %, arredondada (20 de 22 → 91); None se ninguém tinha lugar."""
        if not self.com_lugar:
            return None
        return math.floor(100 * self.vieram / self.com_lugar + 0.5)


@dataclass(frozen=True)
class Barra:
    rotulo: str
    pessoas: int
    largura: int  # em % da maior barra


@dataclass(frozen=True)
class PainelDaLoja:
    ultimos: NumerosDoPeriodo      # os últimos 7 dias
    anteriores: NumerosDoPeriodo   # os 7 dias antes deles, para comparar
    hoje: list                     # MesaDoPainel de hoje que ainda não acabaram (com o QR)
    proximas: int                  # mesas que começam nos próximos 7 dias
    inscritos: int                 # pessoas com lugar nelas
    na_espera: int
    recentes: list                 # MesaDoPainel dos últimos 7 dias, canceladas incluídas
    dias: list                     # Barra por dia da semana (últimas 4 semanas)
    horarios: list                 # Barra por horário de início (últimas 4 semanas)


def painel_da_loja(loja, agora=None):
    """Os números do painel da loja: últimos 7 dias, hoje, próximos 7 dias e os mais cheios.

    Busca as mesas de 4 semanas atrás até 7 dias à frente numa consulta só
    (mais uma para as inscrições), e faz as contas em Python: o número de
    consultas não cresce com o número de mesas.
    """
    agora = agora or timezone.now()
    semana = PERIODO_DO_PAINEL
    confirmadas = Inscricao.objects.filter(status=Inscricao.Status.CONFIRMADO)
    mesas = (
        Mesa.objects.filter(loja=loja)
        .no_intervalo(agora - JANELA_DOS_MAIS_CHEIOS, agora + semana)
        .com_contagens()
        .select_related('jogo', 'organizador')
        .prefetch_related(Prefetch('inscricoes', queryset=confirmadas, to_attr='com_lugar'))
    )
    itens = [_mesa_do_painel(mesa) for mesa in mesas]
    abertas = [item for item in itens if item.mesa.status == Mesa.Status.ABERTA]

    def acabaram(desde, ate):
        return [item for item in abertas if desde < item.mesa.fim <= ate]

    amanha = timezone.make_aware(datetime.combine(timezone.localdate(agora) + timedelta(days=1), time.min))
    proximas = [item for item in abertas if agora < item.mesa.inicio <= agora + semana]
    recentes = [
        item for item in itens
        if (item.mesa.status == Mesa.Status.ABERTA and agora - semana < item.mesa.fim <= agora)
        or (item.mesa.status == Mesa.Status.CANCELADA and agora - semana < item.mesa.inicio <= agora)
    ]
    mais_cheios = [item for item in acabaram(agora - JANELA_DOS_MAIS_CHEIOS, agora) if item.realizada]
    dias, horarios = _dias_e_horarios(mais_cheios)

    return PainelDaLoja(
        ultimos=_numeros(loja, acabaram(agora - semana, agora), _quem_ja_veio(loja, agora - semana)),
        anteriores=_numeros(loja, acabaram(agora - 2 * semana, agora - semana), _quem_ja_veio(loja, agora - 2 * semana)),
        hoje=[item for item in abertas if item.mesa.fim > agora and item.mesa.inicio < amanha],
        proximas=len(proximas),
        inscritos=sum(item.com_lugar for item in proximas),
        na_espera=sum(item.mesa.na_espera for item in proximas),
        recentes=sorted(recentes, key=lambda item: item.mesa.inicio, reverse=True),
        dias=dias,
        horarios=horarios,
    )


def _mesa_do_painel(mesa):
    vieram = {inscricao.usuario_id for inscricao in mesa.com_lugar if inscricao.checkin_em}
    # Quem organiza conta como presente só se a mesa aconteceu (alguém veio).
    presentes = vieram | {mesa.organizador_id} if vieram else set()
    return MesaDoPainel(mesa, len(mesa.com_lugar), len(vieram), frozenset(presentes))


def _numeros(loja, acabaram, ja_vieram):
    """Os números de um período, a partir das mesas abertas que acabaram nele."""
    realizadas = [item for item in acabaram if item.realizada]
    pessoas = set().union(*(item.presentes for item in realizadas))
    # Entrada vale o dia todo: quem joga duas mesas no mesmo dia paga uma só.
    entradas = {(pessoa, timezone.localdate(item.mesa.inicio)) for item in realizadas for pessoa in item.presentes}

    modelo = loja.modelo_cobranca
    if modelo == Loja.ModeloCobranca.HORA_MESA:
        # Hora começada é cobrada inteira, como no custo por pessoa: 3h30 → 4h.
        valor = loja.preco_hora * sum(item.mesa.horas_cobradas for item in realizadas)
    elif modelo == Loja.ModeloCobranca.ENTRADA:
        valor = loja.preco_entrada * len(entradas)
    else:
        valor = None  # só consumo: sem valor em R$ até sabermos o ticket médio

    return NumerosDoPeriodo(
        realizadas=len(realizadas),
        horas=sum((item.mesa.duracao for item in realizadas), timedelta()),
        valor=valor,
        entradas=len(entradas),
        horas_de_pessoas=sum((item.mesa.duracao * len(item.presentes) for item in realizadas), timedelta()),
        vieram=sum(item.vieram for item in acabaram),
        com_lugar=sum(item.com_lugar for item in acabaram),
        pessoas=len(pessoas),
        novas=len(pessoas - ja_vieram),
    )


def _quem_ja_veio(loja, ate):
    """Quem já esteve numa mesa da loja que acabou até `ate`: fez check-in ou organizou uma realizada."""
    acabaram = Mesa.objects.filter(loja=loja, status=Mesa.Status.ABERTA, fim__lte=ate)
    jogaram = Inscricao.objects.filter(mesa__in=acabaram, checkin_em__isnull=False).values_list('usuario_id', flat=True)
    organizaram = acabaram.filter(inscricoes__checkin_em__isnull=False).values_list('organizador_id', flat=True)
    return set(jogaram) | set(organizaram)


def _dias_e_horarios(realizadas):
    """Pessoas presentes por dia da semana (de segunda a domingo) e por horário de início."""
    por_dia, por_horario = Counter(), Counter()
    for item in realizadas:
        inicio = timezone.localtime(item.mesa.inicio)
        por_dia[inicio.weekday()] += len(item.presentes)
        por_horario[inicio.hour] += len(item.presentes)
    dias = _barras([(formatos.DIAS[dia], por_dia[dia]) for dia in range(7)])
    horarios = _barras([(f'{hora}h', por_horario[hora]) for hora in sorted(por_horario)])
    return dias, horarios


def _barras(pares):
    maior = max((pessoas for _, pessoas in pares), default=0) or 1
    return [Barra(rotulo, pessoas, round(100 * pessoas / maior)) for rotulo, pessoas in pares]
