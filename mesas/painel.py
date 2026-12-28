"""O painel da loja: os números das mesas, calculados na hora (M4 e M5).

Tudo sai das mesas e inscrições (nota "10 - Modelos de dados" do vault): não
há contador guardado para ficar desatualizado. As contas (decisões de 2026-12-22):

- mesa realizada: acabou e teve pelo menos 1 check-in;
- presentes numa mesa realizada: quem fez check-in e quem organiza;
- horas de mesa: a duração das realizadas (Ordem das 20h às 23h30 = 3h30);
- presença: check-ins ÷ quem tinha lugar, nas mesas que acabaram, sem as
  canceladas e sem quem organiza (4 com lugar, 1 faltou = 75%);
- pessoas: os presentes, uma vez cada;
- pela 1ª vez: a primeira presença da pessoa na loja, pelo app, foi no período;
- período: 7 dias, 4 semanas ou 12 semanas, sempre em semanas inteiras (30
  dias têm 4 ou 5 quintas, e a comparação mostraria uma subida que não houve);
- o que é costume (quem volta, os horários mais cheios) olha no mínimo 4
  semanas: em 7 dias, quem vem toda quinta pareceria não ter voltado;
- semanas de uso: contam a partir da primeira mesa realizada da loja. As de
  antes do app não são semanas vazias: ficam fora da comparação com o período
  anterior, da média dos horários e das bolinhas dos organizadores.

Uma consulta busca as mesas da janela inteira (o período e o anterior), mais
uma para as inscrições, duas para quem já tinha vindo antes da janela e três
para as horas vazias (o horário da loja e os eventos); as
contas são feitas em Python. O número de consultas não cresce com as mesas.

Fica fora de services.py porque só lê: não muda nada no banco.
"""

import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.db.models import Prefetch
from django.utils import timezone

from . import formatos
from .horarios import Expediente, dias_juntos
from .models import EventoLoja, Inscricao, Jogo, Loja, Mesa
from .services import ATIVAS

SEMANA = timedelta(weeks=1)
MINIMO_DO_COSTUME = 4       # semanas: em 7 dias há pouco para dizer que dia enche ou quem volta
MINIMO_PARA_COMPARAR = 3    # semanas de uso: a 1ª pode ter começado no meio, e sozinha não serve de base
VEZES_PARA_REPETIR = 3      # dias diferentes jogando o mesmo jogo: público para expansões
DIAS_PARA_VOLTAR = 2        # dias diferentes na loja: a pessoa voltou
MAIS_FREQUENTES = 5         # quantos clientes mais frequentes o painel mostra
MESAS_COM_FILA = 5          # quantas mesas com gente de fora a demanda lista
MESAS_COM_SOBRA = 3         # e quantas com mais vagas sobrando
SEMANAS_DA_EVOLUCAO = 8
PEDACO = 30                 # minutos: o painel olha se a loja está vazia de meia em meia hora
VAZIO_QUE_IMPORTA = 120     # minutos seguidos: menos que isso não cabe uma mesa
PRAZO_PARA_VOLTAR = 14      # dias depois da 1ª visita: curto, para caber num mês de teste na loja

# Destaques: cada frase só aparece quando vale a pena dizer.
FILA_QUE_IMPORTA = 3         # pessoas de fora num jogo
REPETIRAM_QUE_IMPORTA = 3    # pessoas que repetiram o jogo


@dataclass(frozen=True)
class Periodo:
    semanas: int
    titulo: str       # 'Últimos 7 dias'
    rotulo: str       # '7 dias', no botão que escolhe o período
    antes: str        # '7 dias antes', na comparação
    anteriores: str   # 'aos 7 dias anteriores', na nota sobre as setas

    @property
    def duracao(self):
        return self.semanas * SEMANA


PERIODOS = (
    Periodo(1, 'Últimos 7 dias', '7 dias', '7 dias antes', 'aos 7 dias anteriores'),
    Periodo(4, 'Últimas 4 semanas', '4 semanas', '4 semanas antes', 'às 4 semanas anteriores'),
    Periodo(12, 'Últimas 12 semanas', '12 semanas', '12 semanas antes', 'às 12 semanas anteriores'),
)
PERIODO_PADRAO = PERIODOS[0]
NIVEIS_DO_MAPA = 4  # tons do mapa de calor, do mais claro ao roxo cheio


def periodo_por_semanas(valor):
    """O período do endereço (?semanas=4). Vazio ou inventado: 7 dias."""
    return next((periodo for periodo in PERIODOS if str(periodo.semanas) == valor), PERIODO_PADRAO)


@dataclass(frozen=True)
class Variacao:
    """Quanto um número mudou em relação ao período anterior, em %: 81h contra 62h → +31."""

    percentual: int

    @property
    def subiu(self):
        return self.percentual > 0

    @property
    def caiu(self):
        return self.percentual < 0

    @property
    def tamanho(self):
        return abs(self.percentual)


def variacao(atual, anterior):
    """A Variacao de `anterior` para `atual` (números, Decimal ou timedelta). None se não houver anterior."""
    if anterior is None or not anterior:
        return None
    return Variacao(math.floor(100 * float((atual - anterior) / anterior) + 0.5))


@dataclass(frozen=True)
class Destaque:
    """Uma frase do topo do painel, puxada por um número que aparece grande.

    Ex.: "11" + "pessoas ficaram de fora das mesas de Catan." + "Vale outro
    exemplar ou mais mesas." O tom muda a cor da borda; o texto diz o mesmo.
    """

    numero: str           # '11', '19h'
    texto: str
    acao: str = ''        # o que fazer, quando há
    tom: str = 'neutro'   # 'bom', 'atencao' ou 'neutro'

    @property
    def frase(self):
        return ' '.join(parte for parte in (self.numero, self.texto, self.acao) if parte)


@dataclass(frozen=True)
class MesaDoPainel:
    mesa: Mesa
    com_lugar: int        # inscritos confirmados
    jogaram: frozenset    # ids de quem fez check-in
    espera: int           # na lista de espera (numa mesa que acabou: ficaram de fora)
    presentes: frozenset  # ids de quem esteve: quem fez check-in e, se alguém veio, quem organiza

    @property
    def vieram(self):
        return len(self.jogaram)

    @property
    def livres(self):
        """Vagas que ninguém ocupou."""
        return max(self.mesa.vagas - self.com_lugar, 0)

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
class Organizador:
    """Quem organizou mesas realizadas no período, e o público que elas trouxeram."""

    pessoa: object          # o usuário
    mesas: int              # realizadas
    horas: timedelta
    valor: Decimal | None   # só na cobrança por hora de mesa: na entrada e no consumo, o valor é da pessoa
    trouxe: int             # quem fez check-in nas mesas dele, uma vez cada, sem ele mesmo
    novas: int              # dessas, quem estreou na loja numa mesa dele
    # Por semana do período em que a loja já usava o app, da mais antiga à atual: teve
    # mesa realizada? None com uma semana só (nos 7 dias e na loja que acabou de começar).
    regularidade: tuple | None

    @property
    def ja_vinham(self):
        """Quem ele trouxe e já tinha vindo à loja antes."""
        return self.trouxe - self.novas

    @property
    def semanas(self):
        """Em quantas dessas semanas teve mesa realizada ("em 3 de 4 semanas"); None sem a regularidade."""
        return None if self.regularidade is None else sum(self.regularidade)


@dataclass(frozen=True)
class JogoDoPainel:
    """Um jogo no período, com os sinais de gargalo (decisão de 2026-12-22)."""

    jogo: Jogo
    mesas: int            # realizadas
    pessoas: int          # presentes, uma vez cada
    horas: timedelta
    com_fila: int         # mesas que acabaram com gente na lista de espera
    de_fora: int          # quem continuou na espera até o fim, somando as mesas
    ao_mesmo_tempo: int   # tabuleiro: o máximo de mesas realizadas que se cruzaram (exemplares em uso)
    repetiram: int        # pessoas que jogaram em 3 dias diferentes ou mais

    @property
    def tabuleiro(self):
        """A cor da barra: a mesma da legenda de RPG e tabuleiro."""
        return self.jogo.tipo == Jogo.Tipo.TABULEIRO


@dataclass(frozen=True)
class TipoDoPainel:
    chave: str    # 'rpg' ou 'tabuleiro' (a cor no gráfico)
    rotulo: str   # 'RPG' ou 'Tabuleiro'
    mesas: int
    pessoas: int
    horas: timedelta
    parte: int    # % das horas de mesa do período


@dataclass(frozen=True)
class AoMesmoTempo:
    """Aviso dos próximos 7 dias: mesas do mesmo jogo de tabuleiro que se cruzam."""

    jogo: Jogo
    quando: datetime  # quando o número de mesas ao mesmo tempo chega ao máximo
    mesas: int


@dataclass(frozen=True)
class Frequente:
    pessoa: object  # o usuário
    dias: int       # dias diferentes em que jogou


@dataclass(frozen=True)
class Frequencia:
    """Quem volta, no período escolhido ou nas últimas 4 semanas, o que for maior."""

    pessoas: int       # presentes, uma vez cada
    voltaram: int      # dessas, quem esteve em 2 dias diferentes ou mais
    frequentes: list   # Frequente: até 5, com 2 dias ou mais jogando, de quem mais veio para quem menos

    @property
    def percentual(self):
        """Quem voltou, em %, arredondado (26 de 34 → 76); None sem pessoas."""
        if not self.pessoas:
            return None
        return math.floor(100 * self.voltaram / self.pessoas + 0.5)


@dataclass(frozen=True)
class PrimeiraVisita:
    """De quem veio pela 1ª vez entre `de` e `ate`, quantos voltaram em até 14 dias."""

    de: date
    ate: date      # quem estreou depois disso ainda está no prazo, e não entra
    pessoas: int
    voltaram: int


@dataclass(frozen=True)
class ParteDaBarra:
    chave: str    # a cor
    parte: int    # %


@dataclass(frozen=True)
class Origens:
    """Por onde chegaram à mesa os jogadores que vieram (check-ins). Só entram os que dá para saber."""

    agenda: int
    link: int
    novas: int            # dos que estreavam na loja
    novas_da_agenda: int

    @property
    def partes(self):
        agenda = math.floor(100 * self.agenda / (self.agenda + self.link) + 0.5)
        return [ParteDaBarra(chave, parte) for chave, parte in (('agenda', agenda), ('link', 100 - agenda)) if parte]


@dataclass(frozen=True)
class HorasVazias:
    """As horas em que a loja estava aberta, sem mesa nem evento no site."""

    abertas: timedelta
    vazias: timedelta
    sempre: list   # ('Terça a sexta', '14h–19h'): vazias em todas as semanas

    @property
    def em_uso(self):
        return self.abertas - self.vazias

    @property
    def percentual(self):
        """Do tempo aberto, quanto teve mesa ou evento: no painel, barra cheia é sempre boa notícia."""
        return math.floor(100 * (self.em_uso / self.abertas) + 0.5)


@dataclass(frozen=True)
class Demanda:
    """A procura nas mesas que acabaram no período: as vagas que encheram, a fila e a sobra."""

    inscritos: int     # com lugar
    vagas: int
    com_fila: list     # MesaDoPainel com gente que ficou de fora, da maior fila para a menor (até 5)
    com_sobra: list    # MesaDoPainel com vagas livres, da maior sobra para a menor (até 3)
    total_com_fila: int   # todas, e não só as que a lista mostra
    total_com_sobra: int

    @property
    def mais_com_fila(self):
        """Quantas não couberam na lista: "e mais 4 mesas"."""
        return self.total_com_fila - len(self.com_fila)

    @property
    def mais_com_sobra(self):
        return self.total_com_sobra - len(self.com_sobra)

    @property
    def preenchidas(self):
        """Em %, arredondada (36 de 50 → 72); None sem vagas."""
        if not self.vagas:
            return None
        return math.floor(100 * self.inscritos / self.vagas + 0.5)


@dataclass(frozen=True)
class SemanaDaEvolucao:
    """Um bloco de 7 dias, contado para trás a partir de agora: o último é "os últimos 7 dias"."""

    inicio: date          # o dia em que o bloco começa (26/11 12h → 26/11)
    fim: date
    horas: timedelta      # de mesa, nas realizadas que acabaram no bloco
    pessoas: int          # presentes nelas, uma vez cada
    altura_horas: int     # em % da semana com mais horas
    altura_pessoas: int   # em % da semana com mais pessoas
    maior_em_horas: bool = False    # a coluna mais alta, se for maior que a atual: também leva o número
    maior_em_pessoas: bool = False
    no_periodo: bool = False        # faz parte do período escolhido: em roxo


@dataclass(frozen=True)
class Celula:
    pessoas: int  # em média, por semana
    nivel: int    # 0 (vazia) a 4 (a mais cheia): o tom do mapa

    @property
    def texto(self):
        """O número na célula: "6", "<1" quando teve gente, mas menos de 1 por semana, e nada na vazia."""
        if not self.nivel:
            return ''
        return str(self.pessoas) if self.pessoas else '<1'


@dataclass(frozen=True)
class LinhaDoMapa:
    dia: str      # 'Seg'
    celulas: list  # Celula, uma por horário de início do mapa


@dataclass(frozen=True)
class MapaDeCalor:
    """Média de pessoas por dia da semana (linhas, de segunda a domingo) e horário de início (colunas)."""

    horarios: list  # '14h', '19h': só os horários em que alguma mesa começou
    linhas: list    # LinhaDoMapa
    semanas: int    # as da média: o período, sem as de antes de a loja usar o app
    fora_do_costume: bool = False  # algum horário com mesa em metade das semanas ou menos


@dataclass(frozen=True)
class PainelDaLoja:
    periodo: Periodo
    destaques: list                # Destaque, do mais importante para o menos
    ultimos: NumerosDoPeriodo             # o período escolhido
    # O período de mesmo tamanho antes dele; None sem mesas nele ou se a loja ainda não usava o app nele todo.
    anteriores: NumerosDoPeriodo | None
    variacoes: dict                # Variacao (ou None) de cada número em relação ao período anterior
    organizadores: list            # Organizador, de quem mais trouxe gente para quem menos
    jogos: list                    # JogoDoPainel, do que juntou mais gente para o que juntou menos
    tipos: list                    # TipoDoPainel: RPG e tabuleiro
    frequencia: Frequencia
    primeira_visita: PrimeiraVisita | None  # None se ninguém estreou nesses dias
    demanda: Demanda
    origens: Origens | None        # None se não dá para saber de ninguém
    vazias: HorasVazias | None     # None sem o horário da loja, ou antes da primeira mesa
    evolucao: list                 # SemanaDaEvolucao das últimas 8 semanas, da mais antiga para a mais recente
    hoje: list                     # MesaDoPainel de hoje que ainda não acabaram (com o QR)
    proximas: int                  # mesas que começam nos próximos 7 dias
    inscritos: int                 # pessoas com lugar nelas
    na_espera: int
    ao_mesmo_tempo: list           # AoMesmoTempo nos próximos 7 dias
    recentes: list                 # MesaDoPainel dos últimos 7 dias, canceladas incluídas
    semanas_do_costume: int        # o período de "quem volta" e do mapa: o escolhido, com no mínimo 4 semanas
    mapa: MapaDeCalor | None       # None sem mesas realizadas nele


def painel_da_loja(loja, periodo=PERIODO_PADRAO, agora=None):
    """Os números do painel da loja: o período escolhido, hoje, os próximos 7 dias e os mais cheios."""
    agora = agora or timezone.now()
    desde = agora - periodo.duracao
    semanas_do_costume = max(periodo.semanas, MINIMO_DO_COSTUME)
    semanas_da_janela = max(2 * periodo.semanas, semanas_do_costume, SEMANAS_DA_EVOLUCAO)
    janela = agora - semanas_da_janela * SEMANA

    ativas = Inscricao.objects.filter(status__in=ATIVAS).select_related('usuario')
    mesas = (
        Mesa.objects.filter(loja=loja)
        .no_intervalo(janela, agora + SEMANA)
        .select_related('jogo', 'organizador')
        .prefetch_related(Prefetch('inscricoes', queryset=ativas, to_attr='ativas'))
    )
    itens = [_mesa_do_painel(mesa) for mesa in mesas]
    usuarios = {inscricao.usuario_id: inscricao.usuario for mesa in mesas for inscricao in mesa.ativas}
    abertas = [item for item in itens if item.mesa.status == Mesa.Status.ABERTA]

    def acabaram(de, ate):
        return [item for item in abertas if de < item.mesa.fim <= ate]

    na_janela = acabaram(janela, agora)
    ja_vieram = _quem_ja_veio(loja, janela)
    estreias = _estreias(na_janela, ja_vieram)
    # Alguém veio antes da janela: a loja já usava o app em todas as semanas que o painel olha.
    semanas_de_uso = semanas_da_janela if ja_vieram else _semanas_de_uso(na_janela, agora)
    no_periodo = acabaram(desde, agora)
    da_para_comparar = semanas_de_uso >= max(2 * periodo.semanas, MINIMO_PARA_COMPARAR)
    anteriores = acabaram(desde - periodo.duracao, desde) if da_para_comparar else []

    amanha = timezone.make_aware(datetime.combine(timezone.localdate(agora) + timedelta(days=1), time.min))
    proximas = [item for item in abertas if agora < item.mesa.inicio <= agora + SEMANA]
    recentes = [
        item for item in itens
        if (item.mesa.status == Mesa.Status.ABERTA and agora - SEMANA < item.mesa.fim <= agora)
        or (item.mesa.status == Mesa.Status.CANCELADA and agora - SEMANA < item.mesa.inicio <= agora)
    ]
    do_costume = acabaram(agora - semanas_do_costume * SEMANA, agora)
    semanas_do_mapa = min(semanas_do_costume, semanas_de_uso)
    no_mapa = [item for item in do_costume if item.realizada]
    medias = _medias(_por_dia_e_hora(no_mapa), semanas_do_mapa)
    costume = _de_costume(no_mapa, semanas_do_mapa)

    ultimos = _numeros(loja, no_periodo, estreias)
    anteriores = _numeros(loja, anteriores, estreias) if anteriores else None
    organizadores = _organizadores(loja, no_periodo, estreias, min(periodo.semanas, semanas_de_uso), agora)
    jogos = _jogos(no_periodo)
    return PainelDaLoja(
        periodo=periodo,
        # Em 7 dias, o horário mais cheio viria de outras 4 semanas: fica só no mapa, que diz de quando é.
        destaques=_destaques(organizadores, jogos, medias if periodo.semanas >= MINIMO_DO_COSTUME else {}, costume),
        ultimos=ultimos,
        anteriores=anteriores,
        variacoes=_variacoes(ultimos, anteriores),
        organizadores=organizadores,
        jogos=jogos,
        tipos=_tipos(no_periodo),
        frequencia=_frequencia(do_costume, usuarios),
        primeira_visita=_primeira_visita(na_janela, estreias, semanas_do_costume, agora),
        demanda=_demanda(no_periodo),
        origens=_origens(no_periodo, estreias),
        vazias=_horas_vazias(loja, na_janela, semanas_do_mapa, agora),
        evolucao=_evolucao(abertas, agora, periodo.semanas),
        hoje=[item for item in abertas if item.mesa.fim > agora and item.mesa.inicio < amanha],
        proximas=len(proximas),
        inscritos=sum(item.com_lugar for item in proximas),
        na_espera=sum(item.espera for item in proximas),
        ao_mesmo_tempo=_avisos_ao_mesmo_tempo([item.mesa for item in abertas if item.mesa.fim > agora
                                               and item.mesa.inicio <= agora + SEMANA]),
        recentes=sorted(recentes, key=lambda item: item.mesa.inicio, reverse=True),
        semanas_do_costume=semanas_do_costume,
        mapa=_mapa_de_calor(medias, semanas_do_mapa, costume),
    )


def _variacoes(ultimos, anteriores):
    """A variação de cada número do período (as setas dos números grandes)."""
    nomes = ('realizadas', 'horas', 'valor', 'horas_de_pessoas', 'pessoas')
    return {nome: variacao(getattr(ultimos, nome), getattr(anteriores, nome, None)) for nome in nomes}


def _semanas_de_uso(acabaram, agora):
    """Há quantas semanas a loja usa o app: blocos de 7 dias até agora, desde a primeira mesa realizada.

    Ex.: a primeira acabou há 33 dias → 5 semanas. Sem nenhuma realizada, 0.
    """
    primeira = min((item.mesa.fim for item in acabaram if item.realizada), default=None)
    return (agora - primeira) // SEMANA + 1 if primeira else 0


def _destaques(organizadores, jogos, medias, costume=None):
    """Os destaques do topo do painel, nesta ordem, só quando valem a pena (decisão de 2026-12-22):

    1. fila: o jogo com mais gente de fora, a partir de 3;
    2. pessoas novas: o organizador que mais trouxe gente nova, a partir de 1;
    3. horário mais cheio: o dia da semana e a hora de início com mais gente em média (só em 4
       e 12 semanas), entre os que tiveram mesa em mais da metade delas. Empatados no mesmo horário aparecem juntos: "19h de quinta e sexta";
    4. expansões: o jogo com mais gente que jogou em 3 dias ou mais, a partir de 3.

    Cada um começa pelo número (o painel é lido de relance): "11 pessoas ficaram
    de fora das mesas de Catan." A variação das horas de mesa não entra: ela já
    aparece logo abaixo, na seta do número (decisão de 2026-12-23).
    """
    destaques = []

    fila = max(jogos, key=lambda item: item.de_fora, default=None)
    if fila and fila.de_fora >= FILA_QUE_IMPORTA:
        exemplar = fila.jogo.tipo == Jogo.Tipo.TABULEIRO and not fila.jogo.variados
        destaques.append(Destaque(
            str(fila.de_fora), f'pessoas ficaram de fora das mesas de {fila.jogo.nome}.',
            'Vale outro exemplar ou mais mesas.' if exemplar else 'Vale abrir mais mesas.', 'atencao',
        ))

    quem = max(organizadores, key=lambda organizador: organizador.novas, default=None)
    if quem and quem.novas:
        novas = 'pessoa nova' if quem.novas == 1 else 'pessoas novas'
        nome = quem.pessoa.nome_publico
        ponto = '' if nome.endswith('.') else '.'  # "Bruno A." já termina em ponto
        destaques.append(Destaque(str(quem.novas), f'{novas} nas mesas de {nome}{ponto}', tom='bom'))

    dias, hora = _mais_cheios(medias, costume)
    if dias:
        nomes = [formatos.DIAS[dia].lower() for dia in dias]
        quais = ' e '.join(filter(None, [', '.join(nomes[:-1]), nomes[-1]]))
        oque = 'o horário mais cheio' if len(dias) == 1 else 'os horários mais cheios'
        destaques.append(Destaque(f'{hora}h', f'de {quais}: {oque}.'))

    fieis = max((item for item in jogos if not item.jogo.variados), key=lambda item: item.repetiram, default=None)
    if fieis and fieis.repetiram >= REPETIRAM_QUE_IMPORTA:
        publico = 'expansões' if fieis.jogo.tipo == Jogo.Tipo.TABULEIRO else 'suplementos'
        destaques.append(Destaque(
            str(fieis.repetiram), f'pessoas jogaram {fieis.jogo.nome} {VEZES_PARA_REPETIR} vezes ou mais.',
            f'Público para {publico}.', 'bom',
        ))

    return destaques


def _mesa_do_painel(mesa):
    com_lugar = [inscricao for inscricao in mesa.ativas if inscricao.status == Inscricao.Status.CONFIRMADO]
    jogaram = frozenset(inscricao.usuario_id for inscricao in com_lugar if inscricao.checkin_em)
    # Quem organiza conta como presente só se a mesa aconteceu (alguém veio).
    presentes = jogaram | {mesa.organizador_id} if jogaram else frozenset()
    return MesaDoPainel(mesa, len(com_lugar), jogaram, len(mesa.ativas) - len(com_lugar), presentes)


def _estreias(acabaram, ja_vieram):
    """A primeira mesa realizada de cada pessoa na loja, para quem não tinha vindo antes da janela.

    `acabaram` são as mesas da janela que já acabaram; quem está em `ja_vieram`
    esteve numa mesa antes dela, então não estreia aqui.
    """
    estreias = {}
    for item in sorted(acabaram, key=lambda item: item.mesa.inicio):
        for pessoa in item.presentes - ja_vieram:
            estreias.setdefault(pessoa, item)
    return estreias


def _numeros(loja, acabaram, estreias):
    """Os números de um período, a partir das mesas abertas que acabaram nele."""
    realizadas = [item for item in acabaram if item.realizada]
    pessoas = set().union(*(item.presentes for item in realizadas))
    aqui = {item.mesa.pk for item in realizadas}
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
        # Estreou numa destas mesas: a primeira presença da pessoa caiu no período.
        novas=sum(1 for pessoa in pessoas if pessoa in estreias and estreias[pessoa].mesa.pk in aqui),
    )


def _organizadores(loja, acabaram, estreias, semanas, agora):
    """Cada organizador de mesa realizada no período: mesas, horas, R$, quem trouxe e regularidade.

    Ex.: Bruno organizou 4 mesas e 9 pessoas jogaram nelas; 3 estavam na loja
    pela 1ª vez. Quem estreia organizando não dá crédito a ninguém. A
    regularidade conta blocos de 7 dias para trás a partir de agora: "em 4
    de 4 semanas" é quem teve mesa em cada uma delas. `semanas` são as do
    período em que a loja já usava o app.
    """
    por_quem = defaultdict(list)
    for item in acabaram:
        if item.realizada:
            por_quem[item.mesa.organizador].append(item)

    organizadores = []
    for pessoa, mesas in por_quem.items():
        dele = {item.mesa.pk for item in mesas}
        trouxe = set().union(*(item.presentes for item in mesas)) - {pessoa.pk}
        organizadores.append(Organizador(
            pessoa=pessoa,
            mesas=len(mesas),
            horas=sum((item.mesa.duracao for item in mesas), timedelta()),
            valor=(loja.preco_hora * sum(item.mesa.horas_cobradas for item in mesas)
                   if loja.modelo_cobranca == Loja.ModeloCobranca.HORA_MESA else None),
            trouxe=len(trouxe),
            novas=sum(1 for quem in trouxe if quem in estreias and estreias[quem].mesa.pk in dele),
            regularidade=_regularidade(mesas, semanas, agora),
        ))
    return sorted(organizadores, key=lambda o: (-o.trouxe, -o.novas, -o.mesas, o.pessoa.nome_publico))


def _regularidade(mesas, semanas, agora):
    """Por semana, da mais antiga à atual: o organizador teve mesa realizada nela?

    As semanas são blocos de 7 dias para trás a partir de agora, como na evolução.
    Uma semana só não diz nada: None.
    """
    if semanas <= 1:
        return None
    com_mesa = {(agora - item.mesa.fim) // SEMANA for item in mesas}  # 0 = a semana atual
    return tuple(semana in com_mesa for semana in reversed(range(semanas)))


def _jogos(acabaram):
    """Cada jogo do período: mesas, pessoas e horas, e os sinais de gargalo.

    - ficaram de fora: quem continuou na lista de espera até o fim da mesa (a
      espera congela 30 min antes; quem saiu dela não conta);
    - ao mesmo tempo: só nos jogos de tabuleiro, quantas mesas se cruzaram
      (duas de Catan das 19h às 22h: precisou de 2 exemplares);
    - repetiram: presentes em 3 dias diferentes ou mais (público para expansões).

    "Jogos de tabuleiro variados" fica sem os dois últimos: o app não sabe
    que jogo saiu da prateleira.
    """
    por_jogo = defaultdict(list)
    for item in acabaram:
        if item.realizada or item.espera:
            por_jogo[item.mesa.jogo].append(item)

    jogos = []
    for jogo, itens in por_jogo.items():
        realizadas = [item for item in itens if item.realizada]
        dias = defaultdict(set)  # pessoa -> dias em que jogou
        for item in realizadas:
            for pessoa in item.presentes:
                dias[pessoa].add(timezone.localdate(item.mesa.inicio))
        exemplares = jogo.tipo == Jogo.Tipo.TABULEIRO and not jogo.variados
        jogos.append(JogoDoPainel(
            jogo=jogo,
            mesas=len(realizadas),
            pessoas=len(dias),
            horas=sum((item.mesa.duracao for item in realizadas), timedelta()),
            com_fila=sum(1 for item in itens if item.espera),
            de_fora=sum(item.espera for item in itens),
            ao_mesmo_tempo=max((n for _, n in _picos([item.mesa for item in realizadas])), default=1)
            if exemplares and realizadas else 0,
            repetiram=0 if jogo.variados else sum(1 for d in dias.values() if len(d) >= VEZES_PARA_REPETIR),
        ))
    return sorted(jogos, key=lambda j: (-j.pessoas, -j.mesas, j.jogo.nome))


def _tipos(acabaram):
    """RPG e tabuleiro lado a lado: mesas realizadas, pessoas e horas."""
    por_tipo = []
    for tipo in Jogo.Tipo:
        realizadas = [item for item in acabaram if item.realizada and item.mesa.jogo.tipo == tipo]
        if realizadas:
            por_tipo.append((tipo, realizadas, sum((item.mesa.duracao for item in realizadas), timedelta())))
    total = sum((horas for *_, horas in por_tipo), timedelta()) or timedelta(1)
    return [
        TipoDoPainel(
            chave=tipo.value,
            rotulo=tipo.label,
            mesas=len(realizadas),
            pessoas=len(set().union(*(item.presentes for item in realizadas))),
            horas=horas,
            parte=round(100 * horas / total),
        )
        for tipo, realizadas, horas in por_tipo
    ]


def _avisos_ao_mesmo_tempo(mesas):
    """Mesas do mesmo jogo de tabuleiro que se cruzam: "confira se há 2 exemplares livres"."""
    por_jogo = defaultdict(list)
    for mesa in mesas:
        if mesa.jogo.tipo == Jogo.Tipo.TABULEIRO and not mesa.jogo.variados:
            por_jogo[mesa.jogo].append(mesa)
    avisos = [AoMesmoTempo(jogo, quando, n) for jogo, lista in por_jogo.items() for quando, n in _picos(lista)]
    return sorted(avisos, key=lambda aviso: aviso.quando)


def _picos(mesas):
    """Os momentos em que 2 ou mais mesas se cruzam: (quando, quantas), um por grupo encadeado.

    Ex.: A das 19h às 22h, B das 20h às 23h e C das 21h à meia-noite formam um
    grupo; às 21h, as 3 estão acontecendo → [(21h, 3)]. Com as mesas em ordem de
    início, o máximo sempre acontece no início de alguma delas.
    """
    picos, grupo, fim_do_grupo, maior = [], [], None, None
    for mesa in sorted(mesas, key=lambda mesa: mesa.inicio):
        if fim_do_grupo is not None and mesa.inicio >= fim_do_grupo:  # não cruza com o grupo: fecha
            picos.append(maior)
            grupo, maior = [], None
        grupo.append(mesa)
        fim_do_grupo = max(fim_do_grupo, mesa.fim) if len(grupo) > 1 else mesa.fim
        agora_juntas = sum(1 for outra in grupo if outra.fim > mesa.inicio)
        if maior is None or agora_juntas > maior[1]:
            maior = (mesa.inicio, agora_juntas)
    if maior:
        picos.append(maior)
    return [pico for pico in picos if pico[1] >= 2]


def _frequencia(acabaram, usuarios):
    """Quem voltou (2 dias diferentes ou mais) e os clientes mais frequentes, pelo nome público.

    Duas mesas no mesmo dia contam uma vez. Os mais frequentes contam só os dias
    em que a pessoa jogou: os organizadores vêm toda semana e já têm a seção deles.
    """
    na_loja, jogando = defaultdict(set), defaultdict(set)  # pessoa -> dias
    for item in acabaram:
        if item.realizada:
            dia = timezone.localdate(item.mesa.inicio)
            for pessoa in item.presentes:
                na_loja[pessoa].add(dia)
            for pessoa in item.jogaram:
                jogando[pessoa].add(dia)
    frequentes = sorted(
        (Frequente(usuarios[pessoa], len(dias)) for pessoa, dias in jogando.items() if len(dias) >= DIAS_PARA_VOLTAR),
        key=lambda frequente: (-frequente.dias, frequente.pessoa.nome_publico),
    )
    return Frequencia(
        pessoas=len(na_loja),
        voltaram=sum(1 for dias in na_loja.values() if len(dias) >= DIAS_PARA_VOLTAR),
        frequentes=frequentes[:MAIS_FREQUENTES],
    )


def _primeira_visita(acabaram, estreias, semanas, agora):
    """Quem estreou na loja e voltou, noutro dia, em até 14 dias (combinado em 2026-12-27).

    Ex.: Ana veio pela 1ª vez em 5/1 e de novo em 15/1 → voltou. Caio veio em
    5/1 e não apareceu até 19/1 → não voltou. Quem estreou em 25/1 só entra na
    conta em 9/2, quando os 14 dias acabam. São `semanas` semanas de estreias,
    as mais recentes que já tiveram o prazo inteiro.
    """
    ate = timezone.localdate(agora) - timedelta(days=PRAZO_PARA_VOLTAR + 1)
    de = ate - semanas * SEMANA + timedelta(days=1)
    dias = defaultdict(set)
    for item in acabaram:
        for pessoa in item.presentes:
            dias[pessoa].add(timezone.localdate(item.mesa.inicio))
    primeiras = {pessoa: timezone.localdate(item.mesa.inicio) for pessoa, item in estreias.items()}
    primeiras = {pessoa: dia for pessoa, dia in primeiras.items() if de <= dia <= ate}
    if not primeiras:
        return None
    prazo = timedelta(days=PRAZO_PARA_VOLTAR)
    voltaram = sum(1 for pessoa, dia in primeiras.items() if any(dia < outro <= dia + prazo for outro in dias[pessoa]))
    return PrimeiraVisita(de, ate, len(primeiras), voltaram)


def _origens(acabaram, estreias):
    """Agenda ou link, uma vez por check-in, e quantas das pessoas novas acharam a mesa no site."""
    contagem, novas = Counter(), Counter()
    for item in acabaram:
        for inscricao in item.mesa.ativas:
            if inscricao.checkin_em and inscricao.origem:
                contagem[inscricao.origem] += 1
                if estreias.get(inscricao.usuario_id) is item:
                    novas[inscricao.origem] += 1
    if not contagem:
        return None
    agenda, link = Inscricao.Origem.AGENDA, Inscricao.Origem.LINK
    return Origens(contagem[agenda], contagem[link], novas.total(), novas[agenda])


def _horas_vazias(loja, acabaram, semanas, agora):
    """As horas abertas sem mesa nem evento, nas últimas `semanas` semanas, até ontem (nota 14 do vault).

    - Vale a mesa que aconteceu. Hora com evento da loja não é vazia, nem com o
      evento que não tira lugares.
    - Quinta, aberta das 14h às 22h, com uma mesa das 19h às 22h e outra das
      19h30 às 21h30: 3 horas com mesa e 5 vazias. Duas mesas juntas não contam
      a hora duas vezes.
    - "Sempre vazias" são os pedaços de 2 horas ou mais vazios em todas as
      semanas, a partir da segunda.
    """
    if not semanas:
        return None
    ate = timezone.localdate(agora)
    de = ate - semanas * SEMANA
    expediente = Expediente.da_loja(loja, de, ate)
    if not expediente.semana:
        return None
    comeco, fim = (timezone.make_aware(datetime.combine(dia, time.min)) for dia in (de, ate + timedelta(days=1)))
    eventos = EventoLoja.objects.filter(loja=loja).no_intervalo(comeco, fim).values_list('inicio', 'fim')
    ocupado = [(item.mesa.inicio, item.mesa.fim) for item in acabaram if item.realizada] + list(eventos)

    pedaco = timedelta(minutes=PEDACO)
    abertos, vazios = Counter(), Counter()  # (dia da semana, minutos desde a meia-noite) -> em quantas semanas
    for n in range(semanas * 7):
        data = de + timedelta(days=n)
        meia_noite = timezone.make_aware(datetime.combine(data, time.min))
        for abre, fecha in expediente.dia(data).aberturas:
            nesse_dia = [(i, f) for i, f in ocupado if i < fecha and f > abre]
            while abre < fecha:
                quando = data.weekday(), int((abre - meia_noite).total_seconds() // 60)
                abertos[quando] += 1
                if not any(i < abre + pedaco and f > abre for i, f in nesse_dia):
                    vazios[quando] += 1
                abre += pedaco
    if not abertos:
        return None
    sempre = {quando for quando, vezes in vazios.items() if vezes == abertos[quando] >= 2}
    textos = [_faixas(sorted(minuto for dia, minuto in sempre if dia == n)) for n in range(7)]
    return HorasVazias(
        abertas=abertos.total() * pedaco, vazias=vazios.total() * pedaco,
        sempre=[(dias, texto) for dias, texto in dias_juntos(textos) if texto],
    )


def _faixas(minutos):
    """Os pedaços seguidos, juntos: [840, 870, ..., 1110] → "14h–19h". Só os de 2 horas ou mais."""
    faixas = []
    for minuto in minutos:
        if faixas and faixas[-1][1] == minuto:
            faixas[-1][1] = minuto + PEDACO
        else:
            faixas.append([minuto, minuto + PEDACO])

    def hora(minuto):
        return formatos.hora_do_relogio(time(minuto // 60 % 24, minuto % 60))
    return ' e '.join(f'{hora(de)}–{hora(ate)}' for de, ate in faixas if ate - de >= VAZIO_QUE_IMPORTA)


def _demanda(acabaram):
    """Vagas preenchidas (inscritos ÷ vagas, realizadas ou não) e as mesas com fila e com sobra.

    Ex.: 36 inscritos em 50 vagas = 72%. A mesa de 5 vagas com 3 inscritos e
    2 na espera (a loja estava cheia) aparece nas duas listas: sobrou vaga na
    mesa, e faltou lugar na loja.
    """
    def mais_recente(item):
        return item.mesa.inicio

    com_fila = sorted((item for item in acabaram if item.espera), key=mais_recente, reverse=True)
    com_sobra = sorted((item for item in acabaram if item.livres), key=mais_recente, reverse=True)
    return Demanda(
        inscritos=sum(item.com_lugar for item in acabaram),
        vagas=sum(item.mesa.vagas for item in acabaram),
        # sorted é estável: da maior para a menor, e entre iguais a mais recente primeiro.
        com_fila=sorted(com_fila, key=lambda item: item.espera, reverse=True)[:MESAS_COM_FILA],
        com_sobra=sorted(com_sobra, key=lambda item: item.livres, reverse=True)[:MESAS_COM_SOBRA],
        total_com_fila=len(com_fila),
        total_com_sobra=len(com_sobra),
    )


def _evolucao(abertas, agora, do_periodo=1):
    """Horas de mesa e pessoas nas últimas 8 semanas, em blocos de 7 dias até agora."""
    semanas = []
    for n in reversed(range(SEMANAS_DA_EVOLUCAO)):
        ate = agora - n * SEMANA
        realizadas = [item for item in abertas if ate - SEMANA < item.mesa.fim <= ate and item.realizada]
        semanas.append((
            ate - SEMANA, ate,
            sum((item.mesa.duracao for item in realizadas), timedelta()),
            len(set().union(*(item.presentes for item in realizadas))),
        ))
    mais_horas = max(horas for _, _, horas, _ in semanas) or timedelta(1)
    mais_pessoas = max(pessoas for *_, pessoas in semanas) or 1

    def maior(valores):
        """Qual semana ganha o número além da atual: a mais alta (a mais recente, no empate), se passar da atual."""
        n = max(range(len(valores)), key=lambda n: (valores[n], n))
        return n if valores[n] > valores[-1] else None

    maior_em_horas = maior([horas for _, _, horas, _ in semanas])
    maior_em_pessoas = maior([pessoas for *_, pessoas in semanas])
    return [
        SemanaDaEvolucao(
            inicio=timezone.localdate(de), fim=timezone.localdate(ate), horas=horas, pessoas=pessoas,
            altura_horas=round(100 * horas / mais_horas), altura_pessoas=round(100 * pessoas / mais_pessoas),
            maior_em_horas=n == maior_em_horas, maior_em_pessoas=n == maior_em_pessoas,
            no_periodo=n >= SEMANAS_DA_EVOLUCAO - do_periodo,
        )
        for n, (de, ate, horas, pessoas) in enumerate(semanas)
    ]


def _quem_ja_veio(loja, ate):
    """Quem já esteve numa mesa da loja que acabou até `ate`: fez check-in ou organizou uma realizada."""
    acabaram = Mesa.objects.filter(loja=loja, status=Mesa.Status.ABERTA, fim__lte=ate)
    jogaram = Inscricao.objects.filter(mesa__in=acabaram, checkin_em__isnull=False).values_list('usuario_id', flat=True)
    organizaram = acabaram.filter(inscricoes__checkin_em__isnull=False).values_list('organizador_id', flat=True)
    return set(jogaram) | set(organizaram)


def _por_dia_e_hora(realizadas):
    """Pessoas presentes por (dia da semana, hora de início): (3, 19) é quinta às 19h."""
    contagem = Counter()
    for item in realizadas:
        inicio = timezone.localtime(item.mesa.inicio)
        contagem[inicio.weekday(), inicio.hour] += len(item.presentes)
    return contagem


def _medias(por_dia_e_hora, semanas):
    """Pessoas por semana em cada (dia, hora), arredondadas: 24 em quatro quintas às 19h → 6.

    Meia pessoa sobe (18 em 4 semanas → 5). Menos de meia fica em 0, e o mapa mostra "<1".
    """
    return {quando: (2 * total + semanas) // (2 * semanas) for quando, total in por_dia_e_hora.items()}


def _de_costume(realizadas, semanas):
    """Os (dia, hora) com mesa em mais da metade das semanas (decisão de 2026-12-27).

    Em 4 semanas: quinta às 19h com mesa em 3 é costume; quarta às 19h só em
    23/12, não, mesmo que tenham vindo 19 pessoas.
    """
    datas = defaultdict(set)
    for item in realizadas:
        inicio = timezone.localtime(item.mesa.inicio)
        datas[inicio.weekday(), inicio.hour].add(inicio.date())
    return {quando for quando, dias in datas.items() if 2 * len(dias) > semanas}


def _mais_cheios(medias, costume=None):
    """(dias, hora) do horário com a maior média; ([], None) quando nenhum se destaca.

    Só concorrem os de costume (`_de_costume`; None: todos).

    Vale o número que aparece no mapa: 24 e 23 pessoas em 4 semanas são 6 e 6, um
    empate. No mesmo horário, os dias saem juntos; em horários diferentes, ou se
    todos empatam, não há "o mais cheio".
    """
    concorrem = {quando: media for quando, media in medias.items() if costume is None or quando in costume}
    maior = max(concorrem.values(), default=0)
    empatados = sorted(quando for quando, media in concorrem.items() if media == maior)
    horas = {hora for _, hora in empatados}
    if not maior or len(horas) > 1 or len(empatados) == len(medias):
        return [], None
    return [dia for dia, _ in empatados], horas.pop()


def _mapa_de_calor(medias, semanas, costume=None):
    """O mapa de "quando a loja enche": de segunda a domingo, nos horários em que alguma mesa começou.

    O número é a média de pessoas por semana, e o tom sai dele: o quarto mais
    próximo da célula mais cheia, de 1 a 4 (com 24 na mais cheia: até 8 pessoas
    → 1, 9 a 14 → 2, 15 a 20 → 3, 21 a 24 → 4). Sem ninguém, a célula fica vazia (0).
    Horário fora do costume fica no 1, por mais gente que tenha vindo. Se nenhum
    é de costume (poucas mesas), todos contam.
    """
    if not medias:
        return None
    horas = sorted({hora for _, hora in medias})
    costume = (medias.keys() if costume is None else medias.keys() & costume) or medias.keys()
    maior = max(medias[quando] for quando in costume) or 1

    def celula(quando):
        if quando not in medias:
            return Celula(0, 0)
        # 4 × pessoas ÷ maior, arredondado (meio para cima), sem float; quem tem gente fica no 1 ou mais.
        pessoas = medias[quando]
        if quando not in costume:
            return Celula(pessoas, 1)
        return Celula(pessoas, max(1, (2 * NIVEIS_DO_MAPA * pessoas + maior) // (2 * maior)))

    return MapaDeCalor(
        horarios=[f'{hora}h' for hora in horas],
        linhas=[LinhaDoMapa(formatos.DIAS_CURTOS[dia], [celula((dia, hora)) for hora in horas]) for dia in range(7)],
        semanas=semanas,
        fora_do_costume=len(costume) < len(medias),
    )
