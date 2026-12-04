"""Regras de negócio do app mesas.

Regras que olham outras linhas do banco ou o relógio (nota "10 - Modelos de
dados" do vault):

- ocupação da loja: o pico de lugares ocupados num horário (este arquivo);
- capacidade: evento ou redução de lugares só se couber (este arquivo);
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
from datetime import datetime

from django.core.exceptions import ValidationError
from django.db.models import Count, Q
from django.utils import timezone

from .models import EventoLoja, Inscricao, Mesa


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
    lista = ocupantes(loja, inicio, fim, excluir_evento)
    instantes = {inicio} | {o.inicio for o in lista if o.inicio > inicio}

    pico = Pico(lugares=0, instante=inicio, ocupantes=())
    for instante in sorted(instantes):
        ativos = tuple(o for o in lista if o.inicio <= instante < o.fim)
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

def _hora(momento):
    return timezone.localtime(momento).strftime('%H:%M')


def _data_hora(momento):
    return timezone.localtime(momento).strftime('em %d/%m às %H:%M')


def _listar(lista):
    return '; '.join(str(o) for o in lista)


def _lugares(n):
    return '1 lugar' if n == 1 else f'{n} lugares'
