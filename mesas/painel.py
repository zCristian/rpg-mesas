"""O painel da loja: os números das mesas, calculados na hora (M4).

Tudo sai das mesas e inscrições (nota "10 - Modelos de dados" do vault): não
há contador guardado para ficar desatualizado. As contas (decisão de 2026-12-22):

- mesa realizada: acabou e teve pelo menos 1 check-in;
- horas de mesa: a duração das realizadas (Ordem das 20h às 23h30 = 3h30);
- presença: check-ins ÷ quem tinha lugar, nas mesas que acabaram, sem as
  canceladas e sem quem organiza (4 com lugar, 1 faltou = 75%);
- pessoas: quem fez check-in e quem organizou as realizadas, uma vez cada;
- pela 1ª vez: a primeira mesa da pessoa na loja, pelo app, foi no período.

Fica fora de services.py porque só lê: não muda nada no banco.
"""

import math
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db.models import Prefetch
from django.utils import timezone

from . import formatos
from .models import Inscricao, Loja, Mesa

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
