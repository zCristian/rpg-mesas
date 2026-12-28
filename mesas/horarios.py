"""Quando a loja abre: a semana normal e as datas diferentes (nota "16 - Área da loja" do vault).

O dia começa pela semana normal, e cada data diferente muda o que havia, na ordem
em que foi cadastrada: as férias fecham o dia, e um "aberta das 14h às 18h" feito
depois reabre. Assim, a última decisão da loja é a que vale.

Loja sem semana cadastrada não tem limite de horário. Com a semana cadastrada, o
dia que falta nela é um dia em que a loja não abre.

Só leitura: quem grava é o services.py.
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from django.utils import timezone

from . import formatos
from .models import DataDiferente, intervalo_no_dia

UM_DIA = timedelta(days=1)


@dataclass(frozen=True)
class Aviso:
    """O que a agenda conta de um dia diferente: "Loja fechada" e o motivo."""

    texto: str
    motivo: str = ''


@dataclass(frozen=True)
class DiaDaLoja:
    data: date
    aberturas: tuple[tuple[datetime, datetime], ...]  # vazia: a loja não abre
    avisos: tuple[Aviso, ...] = ()                    # só nas datas diferentes
    livre: bool = False                               # loja sem horário cadastrado

    @property
    def fechada(self):
        return not self.aberturas

    @property
    def motivo(self):
        return next((aviso.motivo for aviso in self.avisos if aviso.motivo), '')

    @property
    def horario(self):
        """"14h–22h"; com um intervalo fechado no meio, "14h–16h e 18h–22h"."""
        if self.livre:
            return ''
        return ' e '.join(formatos.horario(abre, fecha) for abre, fecha in self.aberturas) or 'Fechada'


class Expediente:
    """O horário de uma loja entre duas datas, em 2 consultas para quantos dias forem."""

    def __init__(self, semana, diferentes):
        self.semana = semana          # {0: (time(14), time(22)), ...}, segunda = 0
        self.diferentes = diferentes  # na ordem em que foram cadastradas
        self._dias = {}

    @classmethod
    def da_loja(cls, loja, de, ate, sem=None):
        """`sem`: uma data diferente que não conta (para ver como fica sem ela)."""
        semana = {h.dia: (h.abre, h.fecha) for h in loja.horarios.all()}
        # Um dia a mais de cada lado: a mesa pode ter começado na véspera e passar da meia-noite.
        diferentes = loja.datas_diferentes.filter(ate__gte=de - UM_DIA, de__lte=ate + UM_DIA)
        return cls(semana, [d for d in diferentes.order_by('criado_em', 'pk') if sem is None or d.pk != sem.pk])

    def dia(self, data):
        if data not in self._dias:
            self._dias[data] = self._montar(data)
        return self._dias[data]

    def _montar(self, data):
        livre = not self.semana
        if livre:
            aberturas = [intervalo_no_dia(data, time.min, time.min)]  # de meia-noite a meia-noite
        elif data.weekday() in self.semana:
            aberturas = [intervalo_no_dia(data, *self.semana[data.weekday()])]
        else:
            aberturas = []
        avisos = []
        for diferente in self.diferentes:
            if not diferente.de <= data <= diferente.ate:
                continue
            if diferente.tipo == DataDiferente.Tipo.FECHADA:
                aberturas, livre = [], False
                avisos = [Aviso('Loja fechada', diferente.motivo)]
                continue
            das, as_ = diferente.intervalo(data)
            if diferente.tipo == DataDiferente.Tipo.OUTRO:
                aberturas, livre = [(das, as_)], False
                avisos = [Aviso(f'Aberta das {formatos.hora(das)} às {formatos.hora(as_)}', diferente.motivo)]
            elif aberturas:  # fechada uma parte; num dia já fechado, não muda nada
                aberturas = _tirar(aberturas, das, as_)
                avisos.append(Aviso(f'Fechada das {formatos.hora(das)} às {formatos.hora(as_)}', diferente.motivo))
        return DiaDaLoja(data, tuple(aberturas), tuple(avisos), livre)

    def cabe(self, inicio, fim):
        """[inicio, fim) está inteiro dentro do horário da loja?"""
        data, ultima = timezone.localdate(inicio) - UM_DIA, timezone.localdate(fim)
        aberturas = []
        while data <= ultima:
            aberturas += self.dia(data).aberturas
            data += UM_DIA
        juntas = []
        for abre, fecha in sorted(aberturas):
            if juntas and abre <= juntas[-1][1]:  # emenda na anterior (loja sem horário, na meia-noite)
                juntas[-1][1] = max(juntas[-1][1], fecha)
            else:
                juntas.append([abre, fecha])
        return any(abre <= inicio and fim <= fecha for abre, fecha in juntas)

    def opcoes(self, de, ate):
        """O que criar mesa oferece em cada dia, em minutos: {'2027-01-15': [[840, 1320]], '2027-01-16': []}.

        None na loja sem horário cadastrado: lá, tudo serve.
        """
        dias = [self.dia(de + timedelta(days=n)) for n in range((ate - de).days + 1)]
        if all(dia.livre for dia in dias):
            return None
        return {
            dia.data.isoformat(): [[_minutos(dia.data, abre), _minutos(dia.data, fecha)] for abre, fecha in dia.aberturas]
            for dia in dias
        }

    def sugestao(self, de, ate, horario, duracao):
        """(data, início) para uma mesa nova: o primeiro dia aberto, em `horario` ou, se não couber, mais cedo."""
        for n in range((ate - de).days + 1):
            data = de + timedelta(days=n)
            querido = timezone.make_aware(datetime.combine(data, horario))
            for abre, fecha in reversed(self.dia(data).aberturas):
                inicio = min(querido, fecha - duracao)
                if inicio >= abre:
                    return data, timezone.localtime(inicio).time()
        return de, horario

    def por_que_nao_cabe(self, inicio, fim):
        """A frase para quem quer marcar fora do horário, ou '' se cabe.

        "A loja fecha às 20h no domingo." Numa data diferente, com o dia e o
        motivo: "A loja não abre na sexta, 15/01: Falta de luz."
        """
        if self.cabe(inicio, fim):
            return ''
        dia = self.dia(timezone.localdate(inicio))
        quando = formatos.no_dia(dia.data, com_data=bool(dia.avisos))
        fim_da_frase = f': {dia.motivo}.' if dia.motivo else '.'
        if dia.fechada:
            return f'A loja não abre {quando}{fim_da_frase}'
        if inicio < dia.aberturas[0][0]:
            return f'A loja abre às {formatos.hora(dia.aberturas[0][0])} {quando}{fim_da_frase}'
        for (_, fecha), (reabre, _) in zip(dia.aberturas, dia.aberturas[1:]):
            if inicio < reabre and fim > fecha:
                return f'A loja fecha das {formatos.hora(fecha)} às {formatos.hora(reabre)} {quando}{fim_da_frase}'
        return f'A loja fecha às {formatos.hora(dia.aberturas[-1][1])} {quando}{fim_da_frase}'


def periodo(diferente, com_no=False):
    """"sexta, 15/01" (ou "na sexta, 15/01"); vários dias, "de 24/12 a 03/01"."""
    if diferente.de == diferente.ate:
        return formatos.no_dia(diferente.de, com_data=True) if com_no else formatos.dia_e_data(diferente.de).lower()
    return f'de {diferente.de:%d/%m} a {diferente.ate:%d/%m}'


def situacao(diferente):
    """"Fechada", "Fechada das 18h às 22h" ou "Aberta das 10h às 23h"."""
    if diferente.tipo == DataDiferente.Tipo.FECHADA:
        return 'Fechada'
    verbo = 'Fechada' if diferente.tipo == DataDiferente.Tipo.PARTE else 'Aberta'
    return f'{verbo} das {formatos.hora_do_relogio(diferente.das)} às {formatos.hora_do_relogio(diferente.as_horas)}'


def semana_agrupada(loja):
    """[("Segunda a sexta", "14h–22h"), ("Sábado", "10h–20h")]: os dias seguidos com o mesmo horário, juntos."""
    horarios = {
        h.dia: f'{formatos.hora_do_relogio(h.abre)}–{formatos.hora_do_relogio(h.fecha)}' for h in loja.horarios.all()
    }
    if not horarios:
        return []
    return dias_juntos([horarios.get(dia, 'Fechada') for dia in range(7)])


def dias_juntos(textos):
    """De segunda a domingo, um texto por dia → os dias seguidos com o mesmo texto, juntos."""
    grupos = []
    for nome, texto in zip(formatos.DIAS, textos):
        if grupos and grupos[-1][1] == texto:
            grupos[-1][0].append(nome)
        else:
            grupos.append(([nome], texto))
    return [
        (nomes[0] if len(nomes) == 1 else f'{nomes[0]} {"e" if len(nomes) == 2 else "a"} {nomes[-1].lower()}', texto)
        for nomes, texto in grupos
    ]


def _minutos(data, momento):
    """Minutos desde a meia-noite daquele dia: 2h da manhã seguinte é 1560."""
    return int((momento - timezone.make_aware(datetime.combine(data, time.min))).total_seconds() // 60)


def _tirar(aberturas, das, as_):
    """As aberturas sem o pedaço [das, as_): 14h–22h sem 16h–18h vira 14h–16h e 18h–22h."""
    sobra = []
    for abre, fecha in aberturas:
        sobra += [(i, f) for i, f in ((abre, min(fecha, das)), (max(abre, as_), fecha)) if i < f]
    return sobra
