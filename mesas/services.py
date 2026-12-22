"""Regras de negócio do app mesas.

Regras que olham outras linhas do banco ou o relógio (nota "10 - Modelos de
dados" do vault):

- ocupação da loja: o pico de lugares ocupados num horário (este arquivo);
- capacidade: evento ou redução de lugares só se couber (este arquivo);
- vagas disponíveis e agenda da loja, que as páginas públicas mostram (este arquivo);
- entrar e sair de uma mesa, lista de espera e check-in (M3/M4).

Por que um módulo separado, e não métodos nos modelos ou nas views:
- as views ficam finas: recebem a requisição, chamam um serviço e
  renderizam a resposta (HTML completo ou parcial HTMX);
- a mesma regra serve à view, ao admin, ao comando `seed_demo` e aos testes;
- os testes (em mesas/tests/) chamam estas funções diretamente, sem tela.

Convenção: funções simples que recebem objetos, usam `transaction.atomic()`
quando alteram mais de um registro e levantam uma exceção quando a regra é
violada. As que dependem do relógio recebem `agora=None`.
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from enum import StrEnum

from django.core.exceptions import ValidationError
from django.db.models import Count, Q
from django.utils import timezone

from .models import EventoLoja, Inscricao, Mesa

DIAS_DA_AGENDA = 7  # a agenda mostra hoje e os 7 dias seguintes


class CapacidadeExcedida(ValidationError):
    """A operação faria a loja passar do limite de lugares em algum horário.

    É um ValidationError: formulários (e o admin) mostram a mensagem sozinhos.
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
