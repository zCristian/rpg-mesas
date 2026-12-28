"""Cria os dados da demo: a loja Dalaran com agenda, jogadores e histórico.

    python manage.py seed_demo             # primeira vez
    python manage.py seed_demo --recriar   # do zero: apaga tudo da loja demo, até as mesas de teste
    python manage.py seed_demo --renovar   # se for outro dia, traz a agenda para hoje
                                           # (o site faz sozinho, todo dia; ver mesas/demo.py)
    python manage.py seed_demo --se-vazio  # só cria se a loja demo estiver vazia
                                           # (usado a cada início do servidor; ver bin/iniciar.sh)

As datas são relativas ao dia em que roda. A programação segue a história da
nota "08 - Demo para apresentação": a mesa de Tormenta na quinta à noite com 2
vagas (R$15 para quem entrar agora, R$12 com ela cheia), uma mesa lotada com lista de espera e 8 semanas de
histórico (check-ins e faltas) para o painel da loja.

Ao renovar, fica o que é de pessoas de verdade e ainda não passou: a mesa que
alguém criou, os eventos cadastrados e o que a equipe mudou na loja. As mesas
de exemplo voltam ao que eram, no mesmo endereço, para os links continuarem.

Tudo cabe no horário da loja (`ABERTA`). Nas festas de fim de ano (`FECHADA`),
a mesa muda para o dia aberto mais perto: sem isso, o painel de janeiro
mostraria uma mesa na noite de Natal.

O histórico tem um perfil por organizador, para cada insight do painel (M5)
contar uma história:
- Bruno (Tormenta, quinta): mesas para iniciantes, chama quem nunca veio: é
  quem traz gente nova;
- Camila (Ordem Paranormal, sexta): sempre lota, com lista de espera;
- Diego (D&D, terça): campanha com o mesmo grupo, quase ninguém novo;
- Larissa (tabuleiro): a tarde de Catan, no sábado, lota com fila e chama quem
  já jogou Catan (o público para expansões); numa quinta, duas mesas de Catan ao
  mesmo tempo (de novo na próxima quinta, para o aviso do painel).
A loja começa menor (terça, quinta e sexta) e cresce ao longo das semanas.

Pode rodar em produção: os usuários da demo não têm senha (ninguém entra com
eles), e só os dados da loja demo são apagados. Se ela virar uma loja de verdade
(sem "demonstração" no admin), o comando não mexe mais nela.

Quem abre o site pode estar esperando a agenda se renovar, então as mesas e as
inscrições são montadas na memória e gravadas de uma vez, em poucas consultas.
"""

import random
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from mesas.horarios import Expediente
from mesas.models import EventoLoja, HorarioDaSemana, Inscricao, Jogo, JogoDaLoja, Loja, LojaMembro, Mesa
from mesas.services import pico_de_ocupacao

LOJA = {
    'slug': 'dalaran',
    'nome': 'Dalaran Games',
    'endereco': 'R. Fernando de Noronha, 212 - fundos - Atiradores',
    'cidade': 'Joinville',
    'lugares': 20,
    'modelo_cobranca': Loja.ModeloCobranca.HORA_MESA,
    'preco_hora': Decimal('20.00'),
    'demonstracao': True,  # aviso nas páginas e fora do Google: a agenda é inventada
}

# Quando a loja abre, de segunda a domingo (confirmado pelo usuário em 2026-12-25).
ABERTA = [('14:00', '22:00')] * 5 + [('10:00', '20:00'), ('14:00', '20:00')]
FECHADA = {(24, 12), (25, 12), (31, 12), (1, 1)}  # (dia, mês)

JOGOS = [  # slug, nome, tipo, variados (a mesa escolhe o jogo na hora)
    ('tormenta20', 'Tormenta20', Jogo.Tipo.RPG, False),
    ('dnd-5e', 'Dungeons & Dragons 5e', Jogo.Tipo.RPG, False),
    ('ordem-paranormal', 'Ordem Paranormal', Jogo.Tipo.RPG, False),
    ('catan', 'Catan', Jogo.Tipo.TABULEIRO, False),
    ('terraforming-mars', 'Terraforming Mars', Jogo.Tipo.TABULEIRO, False),
    ('tabuleiro-variados', 'Jogos de tabuleiro variados', Jogo.Tipo.TABULEIRO, True),
    # Só para a lista de criar mesa. Os de tabuleiro estão no acervo de aluguel da loja.
    ('call-of-cthulhu', 'Call of Cthulhu', Jogo.Tipo.RPG, False),
    ('vampiro-a-mascara', 'Vampiro: A Máscara', Jogo.Tipo.RPG, False),
    ('7-wonders', '7 Wonders', Jogo.Tipo.TABULEIRO, False),
    ('azul', 'Azul', Jogo.Tipo.TABULEIRO, False),
    ('dixit', 'Dixit', Jogo.Tipo.TABULEIRO, False),
    ('ticket-to-ride', 'Ticket to Ride', Jogo.Tipo.TABULEIRO, False),
    ('7-wonders-duel', '7 Wonders Duel', Jogo.Tipo.TABULEIRO, False),
    ('agricola', 'Agricola', Jogo.Tipo.TABULEIRO, False),
    ('blood-rage', 'Blood Rage', Jogo.Tipo.TABULEIRO, False),
    ('camel-up', 'Camel Up', Jogo.Tipo.TABULEIRO, False),
    ('carcassonne', 'Carcassonne', Jogo.Tipo.TABULEIRO, False),
    ('pandemic', 'Pandemic', Jogo.Tipo.TABULEIRO, False),
    ('saboteur', 'Saboteur', Jogo.Tipo.TABULEIRO, False),
    ('splendor', 'Splendor', Jogo.Tipo.TABULEIRO, False),
    ('zombie-dice', 'Zombie Dice', Jogo.Tipo.TABULEIRO, False),
]
# 15 jogos variados, para cada filtro ter o que mostrar: só para 2, para 6 ou mais, rápidos, difíceis.
ACERVO = [  # slug, cópias (inventadas), pessoas de e até, minutos, dificuldade
    ('catan', 2, 3, 4, 90, JogoDaLoja.Dificuldade.MEDIO_LEVE),
    ('terraforming-mars', 1, 1, 5, 120, JogoDaLoja.Dificuldade.MEDIO_PESADO),
    ('7-wonders', 1, 2, 7, 30, JogoDaLoja.Dificuldade.MEDIO_LEVE),
    ('azul', 1, 2, 4, 45, JogoDaLoja.Dificuldade.LEVE),
    ('dixit', 1, 3, 6, 30, JogoDaLoja.Dificuldade.LEVE),
    ('ticket-to-ride', 1, 2, 5, 60, JogoDaLoja.Dificuldade.LEVE),
    ('7-wonders-duel', 1, 2, 2, 30, JogoDaLoja.Dificuldade.MEDIO_LEVE),
    ('agricola', 1, 1, 4, 120, JogoDaLoja.Dificuldade.MEDIO),
    ('blood-rage', 1, 2, 4, 90, JogoDaLoja.Dificuldade.MEDIO),
    ('camel-up', 1, 3, 8, 45, JogoDaLoja.Dificuldade.LEVE),
    ('carcassonne', 1, 2, 5, 45, JogoDaLoja.Dificuldade.LEVE),
    ('pandemic', 1, 2, 4, 60, JogoDaLoja.Dificuldade.MEDIO_LEVE),
    ('saboteur', 1, 3, 10, 30, JogoDaLoja.Dificuldade.LEVE),
    ('splendor', 1, 2, 4, 30, JogoDaLoja.Dificuldade.LEVE),
    ('zombie-dice', 1, 2, 99, 20, JogoDaLoja.Dificuldade.LEVE),
]

# A descrição (nossa, até 100 caracteres) e as tags de cada um. Valem para todas as lojas.
T = Jogo.Tag
TEXTOS = {
    'catan': ('Colonize uma ilha: junte recursos, troque com os outros e construa primeiro.', [T.ESTRATEGIA]),
    'terraforming-mars': ('Cada um comanda uma empresa e ajuda a tornar Marte habitável.', [T.ESTRATEGIA]),
    '7-wonders': ('Escolha uma carta, passe as outras e erga uma maravilha do mundo antigo.', [T.ESTRATEGIA]),
    'azul': ('Pegue azulejos coloridos e monte o mosaico mais bonito.', [T.CASUAL, T.ESTRATEGIA]),
    'dixit': ('Dê uma pista sobre a sua carta, nem óbvia nem difícil demais.', [T.PARTY, T.CASUAL]),
    'ticket-to-ride': ('Junte cartas e ligue cidades com as suas linhas de trem.', [T.CASUAL]),
    '7-wonders-duel': ('A disputa das maravilhas do mundo antigo, só para dois.', [T.ESTRATEGIA]),
    'agricola': ('Cuide de uma fazenda: plante, crie animais e alimente a família.', [T.ESTRATEGIA]),
    'blood-rage': ('Clãs vikings lutam por glória antes do fim do mundo.', [T.ESTRATEGIA]),
    'camel-up': ('Aposte na corrida de camelos mais maluca do deserto.', [T.PARTY, T.CASUAL]),
    'carcassonne': ('Encaixe peças e forme cidades, estradas e campos medievais.', [T.CASUAL]),
    'pandemic': ('Todos juntos contra quatro doenças que se espalham pelo mundo.', [T.COOPERATIVO, T.ESTRATEGIA]),
    'saboteur': ('Cavem até o ouro, mas alguém no grupo pode ser sabotador.', [T.BLEFE, T.PARTY]),
    'splendor': ('Junte pedras preciosas e monte a joalheria mais famosa.', [T.CASUAL, T.ESTRATEGIA]),
    'zombie-dice': ('Você é o zumbi: role os dados, coma cérebros e saiba a hora de parar.', [T.PARTY, T.CASUAL]),
}

EQUIPE = ('equipe.dalaran', 'Equipe', 'Dalaran')
ORGANIZADORES = [
    ('bruno.almeida', 'Bruno', 'Almeida'),    # mestre de Tormenta
    ('camila.rocha', 'Camila', 'Rocha'),      # mestra de Ordem Paranormal
    ('diego.martins', 'Diego', 'Martins'),    # mestre de D&D
    ('larissa.costa', 'Larissa', 'Costa'),    # organiza as mesas de tabuleiro
]
# Para "Falar com quem organiza" aparecer nas mesas de exemplo (2026-12-27). O DDD 00 não existe:
# o WhatsApp abre e diz que o número é inválido, e ninguém de verdade recebe a mensagem.
CELULAR_DE_EXEMPLO = '5500123456789'
JOGADORES = [
    ('ana.souza', 'Ana', 'Souza'), ('caio.ferreira', 'Caio', 'Ferreira'),
    ('eduarda.lima', 'Eduarda', 'Lima'), ('felipe.barbosa', 'Felipe', 'Barbosa'),
    ('gabriela.melo', 'Gabriela', 'Melo'), ('henrique.dias', 'Henrique', 'Dias'),
    ('isabela.nunes', 'Isabela', 'Nunes'), ('joao.pereira', 'João', 'Pereira'),
    ('julia.ramos', 'Júlia', 'Ramos'), ('lucas.teixeira', 'Lucas', 'Teixeira'),
    ('marina.castro', 'Marina', 'Castro'), ('mateus.cardoso', 'Mateus', 'Cardoso'),
    ('natalia.gomes', 'Natália', 'Gomes'), ('otavio.ribeiro', 'Otávio', 'Ribeiro'),
    ('paula.freitas', 'Paula', 'Freitas'), ('rafael.moura', 'Rafael', 'Moura'),
    ('sofia.araujo', 'Sofia', 'Araújo'), ('thiago.lopes', 'Thiago', 'Lopes'),
    ('amanda.rezende', 'Amanda', 'Rezende'), ('arthur.bastos', 'Arthur', 'Bastos'),
    ('bianca.torres', 'Bianca', 'Torres'), ('clara.azevedo', 'Clara', 'Azevedo'),
    ('daniel.prado', 'Daniel', 'Prado'), ('davi.coutinho', 'Davi', 'Coutinho'),
    ('elisa.monteiro', 'Elisa', 'Monteiro'), ('fernando.siqueira', 'Fernando', 'Siqueira'),
    ('giovana.pires', 'Giovana', 'Pires'), ('heloisa.matos', 'Heloísa', 'Matos'),
    ('igor.nascimento', 'Igor', 'Nascimento'), ('jessica.andrade', 'Jéssica', 'Andrade'),
    ('kaique.rodrigues', 'Kaique', 'Rodrigues'), ('laura.medeiros', 'Laura', 'Medeiros'),
    ('leonardo.batista', 'Leonardo', 'Batista'), ('livia.correia', 'Lívia', 'Correia'),
    ('murilo.farias', 'Murilo', 'Farias'), ('nicolas.santana', 'Nicolas', 'Santana'),
    ('olivia.brandao', 'Olívia', 'Brandão'), ('pedro.cunha', 'Pedro', 'Cunha'),
    ('renata.duarte', 'Renata', 'Duarte'), ('samuel.vasconcelos', 'Samuel', 'Vasconcelos'),
    ('tatiana.moraes', 'Tatiana', 'Moraes'), ('vinicius.lacerda', 'Vinícius', 'Lacerda'),
    ('wesley.queiroz', 'Wesley', 'Queiroz'), ('yasmin.freire', 'Yasmin', 'Freire'),
]
PESSOAS_DA_DEMO = [EQUIPE, *ORGANIZADORES, *JOGADORES]
SEMANAS_DE_HISTORICO = 8

DIAS = {'seg': 0, 'ter': 1, 'qua': 2, 'qui': 3, 'sex': 4, 'sab': 5, 'dom': 6}


@dataclass
class Sessao:
    dia: str                # 'qui'
    semanas_atras: int      # 0 = próximos 7 dias; de 1 a 8 = semanas passadas
    inicio: str             # '19:00'
    fim: str                # '22:00'
    jogo: str               # slug do jogo
    titulo: str
    organizador: str        # username
    vagas: int
    confirmados: int
    espera: int = 0
    faltas: int = 0         # só no passado: confirmados que não fizeram check-in
    nivel: str = Mesa.Nivel.TODOS
    descricao: str = ''
    grupo: str = ''         # mesmo grupo de jogadores toda semana (campanha)
    publico: str = ''       # 'novos': quem nunca veio primeiro; 'voltam': quem já veio primeiro;
                            # 'fieis': quem mais jogou este jogo; vazio: sorteio
    cancelada: bool = False
    destaque: bool = False  # a mesa da história da demo


@dataclass
class Evento:
    dia: str
    inicio: str
    fim: str
    titulo: str
    lugares: int
    descricao: str = ''


# O título é o nome da mesa, até 30 caracteres (mesas/forms.py): o jogo e o nível aparecem ao lado.
PROXIMOS_7_DIAS = [  # a agenda que a demo mostra
    Sessao('qui', 0, '19:00', '22:00', 'tormenta20', 'A torre do mago',
           'bruno.almeida', vagas=4, confirmados=2, nivel=Mesa.Nivel.INICIANTE, destaque=True,
           descricao='Aventura curta para conhecer o sistema. Fichas prontas: é só chegar.'),
    Sessao('qui', 0, '19:00', '22:00', 'catan', 'Catan com regras explicadas',
           'larissa.costa', vagas=3, confirmados=1, nivel=Mesa.Nivel.INICIANTE,
           descricao='Partida tranquila; as regras são explicadas antes de começar.'),
    # Ao mesmo tempo que a da Larissa: o painel avisa para conferir os 2 exemplares.
    Sessao('qui', 0, '19:30', '21:30', 'catan', 'Catan para quem já joga',
           'rafael.moura', vagas=3, confirmados=2, nivel=Mesa.Nivel.EXPERIENTE, publico='fieis',
           descricao='Partida completa, sem explicação de regras.'),
    Sessao('sex', 0, '19:00', '22:00', 'ordem-paranormal', 'O sítio abandonado',
           'camila.rocha', vagas=5, confirmados=5, espera=2, publico='voltam',
           descricao='Investigação com clima de terror. Personagens prontos disponíveis.'),
    Sessao('sab', 0, '14:00', '18:00', 'dnd-5e', 'Início de nova campanha',
           'diego.martins', vagas=4, confirmados=2,
           descricao='Sessão zero e primeira aventura. Quem gostar, continua toda semana.'),
    Sessao('sab', 0, '15:00', '18:00', 'terraforming-mars', 'Partida completa',
           'larissa.costa', vagas=3, confirmados=2, nivel=Mesa.Nivel.EXPERIENTE,
           descricao='Para quem já conhece o jogo. Sem expansões.'),
    Sessao('dom', 0, '15:00', '18:00', 'tabuleiro-variados', 'Tarde de jogos de tabuleiro',
           'larissa.costa', vagas=7, confirmados=4,
           descricao='Vários jogos leves; a mesa escolhe na hora.'),
    Sessao('ter', 0, '19:00', '22:00', 'dnd-5e', f'Campanha de terça, sessão {SEMANAS_DE_HISTORICO + 1}',
           'diego.martins', vagas=4, confirmados=4, grupo='campanha-terca'),
]

AVENTURAS = [  # Tormenta do Bruno, da semana passada (1) para a mais antiga (8)
    'O resgate na estrada', 'A cripta do lich', 'O mercado de Valkaria', 'A ponte quebrada',
    'A caçada ao grifo', 'O festival da colheita', 'O templo submerso', 'A taverna do anão',
]
CASOS = [  # Ordem Paranormal da Camila, na mesma ordem
    'Sinais no rádio', 'A casa do lago', 'O hospital fechado', 'A estação de trem',
    'O colégio interno', 'A fazenda', 'O arquivo perdido', 'O primeiro caso',
]

DOMINGOS = {  # semanas atrás: o jogo da tarde de domingo, o título e as vagas (o que o jogo aceita)
    1: ('7-wonders', 'Domingo de 7 Wonders', 6), 2: ('camel-up', 'Corrida de camelos', 7),
    3: ('7-wonders', 'Domingo de 7 Wonders', 6), 4: ('tabuleiro-variados', 'Tarde de jogos de tabuleiro', 7),
    5: ('camel-up', 'Corrida de camelos', 7), 6: ('dixit', 'Domingo de Dixit', 5),
}


def historico():
    """As 8 semanas passadas, uma semana por vez (1 = a semana passada).

    Ver os perfis no começo do arquivo. As faltas e as filas variam de semana a
    semana, para a presença ficar realista (perto de 90%).
    """
    sessoes = []
    for n in range(1, SEMANAS_DE_HISTORICO + 1):
        sessoes += [
            Sessao('ter', n, '19:00', '22:00', 'dnd-5e',
                   f'Campanha de terça, sessão {SEMANAS_DE_HISTORICO + 1 - n}', 'diego.martins',
                   vagas=4, confirmados=4, faltas=1 if n in (3, 6) else 0, grupo='campanha-terca'),
            Sessao('qui', n, '19:00', '22:00', 'tormenta20', AVENTURAS[n - 1], 'bruno.almeida',
                   vagas=4, confirmados=4 if n % 2 else 3, faltas=1 if n in (2, 4, 7) else 0,
                   nivel=Mesa.Nivel.INICIANTE, publico='novos'),
            Sessao('sex', n, '19:00', '22:00', 'ordem-paranormal', CASOS[n - 1],
                   'camila.rocha', vagas=5, confirmados=5, espera=1 + n % 2, faltas=1 if n in (2, 5) else 0,
                   publico='voltam'),
        ]
        if n <= 6:  # o tabuleiro começou duas semanas depois
            jogo, titulo, vagas = DOMINGOS[n]
            sessoes += [
                Sessao('sab', n, '14:00', '17:00', 'catan', 'Tarde de Catan', 'larissa.costa',
                       vagas=3, confirmados=3, espera=3 if n <= 2 else 2 if n <= 4 else 1,
                       faltas=1 if n == 4 else 0, publico='fieis'),
                Sessao('dom', n, '15:00', '18:00', jogo, titulo,
                       'larissa.costa', vagas=vagas, confirmados=0 if n == 4 else 4 + n % 3, faltas=1 if n in (1, 5) else 0,
                       publico='voltam', cancelada=n == 4),
            ]
        if n in (2, 3, 5):
            sessoes.append(Sessao('sab', n, '17:00', '20:00', 'terraforming-mars', 'Partida completa',
                                  'larissa.costa', vagas=3, confirmados=3, nivel=Mesa.Nivel.EXPERIENTE, publico='voltam'))
    sessoes += [
        # Duas mesas de Catan ao mesmo tempo: precisou dos 2 exemplares da loja. Na semana
        # passada, para ela ser a mais cheia: o painel abre nos 7 dias, e as horas sobem.
        Sessao('qui', 1, '19:00', '22:00', 'catan', 'Catan com regras explicadas', 'larissa.costa',
               vagas=3, confirmados=3, espera=1, nivel=Mesa.Nivel.INICIANTE),
        Sessao('qui', 1, '19:30', '21:30', 'catan', 'Catan para quem já joga', 'rafael.moura',
               vagas=3, confirmados=3, nivel=Mesa.Nivel.EXPERIENTE, publico='fieis'),
        # A primeira tentativa de Catan: a única inscrita faltou (mesa não realizada).
        Sessao('sab', 7, '14:00', '17:00', 'catan', 'Tarde de Catan', 'larissa.costa',
               vagas=3, confirmados=1, faltas=1),
    ]
    return sessoes


PROGRAMACAO = PROXIMOS_7_DIAS + historico()

EVENTOS = [  # sempre nos próximos 7 dias; o torneio e o workshop são do tipo que a loja faz
    Evento('sex', '19:00', '22:00', 'Torneio de Lorcana', lugares=12,
           descricao='Inscrições no balcão.'),
    Evento('sab', '10:00', '14:00', 'Workshop de pintura', lugares=8,
           descricao='Inscrições no balcão.'),
    # Na segunda, para não ficar na frente da mesa da história na agenda.
    Evento('seg', '19:00', '22:00', 'Noite de lançamentos', lugares=0,
           descricao='Demonstração de jogos novos da loja.'),
]


def data_da_sessao(hoje, dia, semanas_atras):
    """Próxima `dia` (de amanhã a daqui 7 dias) ou a de N semanas atrás."""
    alvo = DIAS[dia]
    if semanas_atras == 0:
        return hoje + timedelta(days=(alvo - hoje.weekday()) % 7 or 7)
    dias_atras = (hoje.weekday() - alvo) % 7 or 7
    return hoje - timedelta(days=dias_atras + 7 * (semanas_atras - 1))


def fechada(data):
    """A loja não abre nas festas de fim de ano."""
    return (data.day, data.month) in FECHADA


def datas_da_sessao(hoje, s):
    """As datas em que a mesa pode cair, da melhor para a pior.

    É só a de `data_da_sessao`, menos nas festas: aí são os dias mais perto em que
    ela cabe no horário da loja. A mesa das 19h de 24/12 vai para 23/12; a de sexta,
    25/12, também, porque no sábado a loja fecha às 20h. O que passou continua no
    passado, e a agenda continua nos próximos 7 dias.
    """
    data = data_da_sessao(hoje, s.dia, s.semanas_atras)
    if not fechada(data):
        return [data]

    def serve(outra):
        abre, fecha = ABERTA[outra.weekday()]
        no_lugar = outra < hoje if s.semanas_atras else hoje < outra <= hoje + timedelta(days=7)
        return no_lugar and not fechada(outra) and abre <= s.inicio and s.fim <= fecha

    perto = [data + timedelta(days=lado * n) for n in range(1, 8) for lado in (-1, 1)]
    return [outra for outra in perto if serve(outra)]


def reais(valor):
    return f'R${valor:.2f}'.replace('.', ',')


def momento(data, hora):
    h, m = map(int, hora.split(':'))
    return timezone.make_aware(datetime.combine(data, time(h, m)))


class Command(BaseCommand):
    help = 'Cria a loja demo (Dalaran) com agenda da semana, jogadores e histórico.'

    def add_arguments(self, parser):
        modo = parser.add_mutually_exclusive_group()
        modo.add_argument(
            '--recriar', action='store_true',
            help='Apaga todas as mesas e eventos da loja demo e gera tudo de novo, com datas de hoje.',
        )
        modo.add_argument(
            '--renovar', action='store_true',
            help='Se a agenda for de outro dia, gera de novo; o que as pessoas criaram e ainda não passou fica.',
        )
        modo.add_argument(
            '--se-vazio', action='store_true',
            help='Só cria se a loja demo ainda não tiver mesas nem eventos; senão, não mexe em nada.',
        )

    @transaction.atomic
    def handle(self, *args, recriar=False, renovar=False, se_vazio=False, **options):
        self.agora = timezone.now()
        self.hoje = timezone.localdate()

        # Trava a loja: se duas visitas chegam juntas, a segunda espera a primeira e encontra tudo pronto.
        loja = Loja.objects.select_for_update().filter(slug=LOJA['slug']).first()
        if loja and not loja.demonstracao:
            recusa = f'{loja} não é mais uma loja de demonstração. Nada foi mudado.'
            if not (se_vazio or renovar):
                raise CommandError(recusa)
            self.stdout.write(recusa)
            return
        if se_vazio and loja and (loja.mesas.exists() or loja.eventos.exists()):
            # Não toca nem na loja: a equipe pode ter mudado lugares ou preço no admin. Só cadastra
            # o horário, se faltar: a loja que já existia é de antes da área da loja (2026-12-25).
            # O mesmo vale para o acervo e para o celular dos organizadores.
            self.manter = True
            self.cadastrar_horarios(loja)
            self.cadastrar_acervo(loja, self.criar_jogos())
            self.dar_celular_aos_organizadores()
            self.stdout.write('Loja demo já tem dados; nada a fazer.')
            return
        if renovar and loja and loja.demo_renovada_em == self.hoje:
            self.stdout.write('A agenda da demo já é de hoje; nada a fazer.')
            return
        # Renovar mantém o que as pessoas fizeram na loja. Sem a data, a agenda é de uma versão
        # anterior do comando: aí começa do zero.
        self.manter = bool(renovar and loja and loja.demo_renovada_em)

        self.sorteio = random.Random(2026)  # sempre os mesmos "sorteios"
        self.caminhos = random.Random(14)   # por onde cada pessoa chegou: à parte, para não mudar o resto
        self.ocupado = {}                   # username -> [(inicio, fim)] (uma pessoa, um lugar)
        self.grupos = {}
        self.visitas = Counter()            # username -> mesas em que fez check-in
        self.jogou = defaultdict(Counter)   # jogo -> username -> mesas em que fez check-in
        self.inscricoes = []

        if not self.manter:
            loja = self.preparar_loja(pode_apagar=recriar or renovar)
        self.cadastrar_horarios(loja)
        self.apagar_a_agenda(loja)
        jogos = self.criar_jogos()
        self.cadastrar_acervo(loja, jogos)
        self.usuarios = self.criar_usuarios(loja)

        # Eventos primeiro: na vida real são marcados antes das mesas. Na semana das festas
        # não há nenhum: os lugares ficam para as mesas que mudaram de dia.
        if not any(fechada(self.hoje + timedelta(days=n)) for n in range(1, 8)):
            EventoLoja.objects.bulk_create([self.montar_evento(loja, evento) for evento in EVENTOS])
        # Os das semanas passadas, para o painel não chamar de vazia a noite do torneio.
        EventoLoja.objects.bulk_create(
            self.montar_evento(loja, evento, n) for evento in EVENTOS for n in range(1, SEMANAS_DE_HISTORICO + 1)
            if not fechada(data_da_sessao(self.hoje, evento.dia, n))
        )
        # Quem organiza tem o horário guardado antes do sorteio dos jogadores: o Rafael,
        # que organiza o Catan das 19h30, não pode cair como jogador na Tormenta das 19h.
        # As mesas das festas vêm por último: mudam para um dia em que a pessoa esteja livre.
        na_ordem = sorted(PROGRAMACAO, key=lambda s: fechada(data_da_sessao(self.hoje, s.dia, s.semanas_atras)))
        # No mesmo horário, o grupo fixo antes: as outras mesas sorteiam entre quem sobrou.
        programacao = sorted(((s, *self.marcar(s)) for s in na_ordem), key=lambda item: (item[1], not item[0].grupo))
        mesas = [self.montar_mesa(loja, jogos, s, inicio, fim) for s, inicio, fim in programacao]
        abertas = self.so_com_a_loja_aberta(loja, mesas)
        Mesa.objects.bulk_create(abertas)
        gravadas = {id(mesa) for mesa in abertas}
        Inscricao.objects.bulk_create(i for i in self.inscricoes if id(i.mesa) in gravadas)

        # Rede de segurança: a programação acima não pode furar a capacidade. Ao renovar não
        # confere: a mesa de alguém pode ter ocupado o horário, e aí a página diz "loja cheia".
        if not self.manter:
            pico = pico_de_ocupacao(loja, min(m.inicio for m in mesas))
            if pico.lugares > loja.lugares:
                raise CommandError(f'A programação passa da capacidade da loja: {pico}')

        loja.demo_renovada_em = self.hoje
        loja.save(update_fields=['demo_renovada_em'])
        self.resumo(loja, abertas)

    # --- Etapas ---

    def preparar_loja(self, pode_apagar):
        dados = {k: v for k, v in LOJA.items() if k != 'slug'}
        loja, _ = Loja.objects.update_or_create(slug=LOJA['slug'], defaults=dados)
        n_mesas, n_eventos = loja.mesas.count(), loja.eventos.count()
        if (n_mesas or n_eventos) and not pode_apagar:
            raise CommandError(
                f'A loja demo já tem {n_mesas} mesas e {n_eventos} eventos. '
                'Use --recriar para apagá-los e gerar tudo de novo (com as datas de hoje).'
            )
        return loja

    def cadastrar_horarios(self, loja):
        """A semana normal. Ao renovar, só se a loja ainda não tem: a equipe pode ter mudado."""
        if self.manter and loja.horarios.exists():
            return
        if not self.manter:
            loja.datas_diferentes.all().delete()
            loja.horarios.all().delete()
        HorarioDaSemana.objects.bulk_create(
            HorarioDaSemana(loja=loja, dia=dia, abre=time.fromisoformat(abre), fecha=time.fromisoformat(fecha))
            for dia, (abre, fecha) in enumerate(ABERTA)
        )

    def so_com_a_loja_aberta(self, loja, mesas):
        """Ao renovar, a mesa de exemplo não volta num dia que a equipe fechou. O histórico fica inteiro."""
        if not self.manter:
            return mesas
        expediente = Expediente.da_loja(loja, self.hoje, self.hoje + timedelta(days=7))
        return [m for m in mesas if m.inicio <= self.agora or expediente.cabe(m.inicio, m.fim)]

    def conferir(self, objeto, *relacoes):
        """As regras do modelo, sem consultar o banco: chaves e unicidades quem confere é ele, ao gravar.

        Ao renovar não confere: a programação é a mesma, e a equipe pode ter diminuído a loja.
        """
        if not self.manter:
            objeto.full_clean(exclude=relacoes, validate_unique=False, validate_constraints=False)

    def apagar_a_agenda(self, loja):
        """Apaga as mesas e os eventos. Ao renovar, menos os das pessoas de verdade que ainda não passaram.

        Guarda o endereço de cada mesa de exemplo: a que for gerada de novo, com a mesma
        pessoa no mesmo horário, fica com ele, e o link mandado ontem continua abrindo.
        """
        mesas, eventos = loja.mesas.all(), loja.eventos.all()
        if self.manter:
            passou = Q(fim__lte=momento(self.hoje, '00:00'))
            mesas = mesas.filter(passou | Q(organizador__username__in=[username for username, *_ in PESSOAS_DA_DEMO]))
            eventos = eventos.filter(passou | Q(titulo__in=[evento.titulo for evento in EVENTOS]))
        self.enderecos = {
            (organizador, inicio): endereco
            for organizador, inicio, *endereco in mesas.values_list('organizador', 'inicio', 'pk', 'checkin_token')
        }
        mesas.delete()  # as inscrições vão junto (CASCADE)
        eventos.delete()

    def criar_jogos(self):
        """Os jogos, por slug. Ao renovar, só cria os que faltam: a equipe pode ter mudado um nome no admin."""
        jogos = {jogo.slug: jogo for jogo in Jogo.objects.filter(slug__in=[slug for slug, *_ in JOGOS])}
        for slug, nome, tipo, variados in JOGOS:
            if slug not in jogos or not self.manter:
                jogos[slug], _ = Jogo.objects.update_or_create(
                    slug=slug, defaults={'nome': nome, 'tipo': tipo, 'variados': variados})
        # Só o que está em branco: o que foi escrito no site continua.
        mudaram = []
        for slug, (descricao, tags) in TEXTOS.items():
            jogo = jogos[slug]
            if not (jogo.descricao and jogo.tags):
                jogo.descricao, jogo.tags = jogo.descricao or descricao, jogo.tags or list(tags)
                mudaram.append(jogo)
        if mudaram:
            Jogo.objects.bulk_update(mudaram, ['descricao', 'tags'])
        return jogos

    def cadastrar_acervo(self, loja, jogos):
        """Uns poucos jogos de exemplo, só se a loja ainda não tem nenhum: a equipe pode ter posto os dela."""
        if not loja.acervo.exists():
            JogoDaLoja.objects.bulk_create(
                JogoDaLoja(loja=loja, jogo=jogos[slug], copias=copias, pessoas_de=de, pessoas_ate=ate, minutos=minutos, dificuldade=dificuldade)
                for slug, copias, de, ate, minutos, dificuldade in ACERVO)

    def dar_celular_aos_organizadores(self):
        get_user_model().objects.filter(username__in={s.organizador for s in PROGRAMACAO}, celular='').update(
            celular=CELULAR_DE_EXEMPLO, celular_respondido=True,
        )

    def criar_usuarios(self, loja):
        User = get_user_model()
        usuarios = {
            usuario.username: usuario
            for usuario in User.objects.filter(username__in=[username for username, *_ in PESSOAS_DA_DEMO])
        }
        for username, nome, sobrenome in PESSOAS_DA_DEMO:
            if username not in usuarios:
                usuario = User(username=username, first_name=nome, last_name=sobrenome, email=f'{username}@example.com')
                usuario.set_unusable_password()  # ninguém entra com usuário de demo
                usuario.save()
                usuarios[username] = usuario
        self.dar_celular_aos_organizadores()
        LojaMembro.objects.get_or_create(
            loja=loja, usuario=usuarios[EQUIPE[0]], defaults={'papel': LojaMembro.Papel.DONO}
        )
        return usuarios

    def montar_evento(self, loja, e, semanas_atras=0):
        """O que passou não tira lugares: as mesas das festas mudaram de dia, e a conta da capacidade falharia."""
        data = data_da_sessao(self.hoje, e.dia, semanas_atras)
        evento = EventoLoja(loja=loja, titulo=e.titulo, descricao=e.descricao, lugares=0 if semanas_atras else e.lugares,
                            inicio=momento(data, e.inicio), fim=momento(data, e.fim))
        self.conferir(evento, 'loja')
        return evento

    def marcar(self, s):
        """(início, fim) da mesa, com o horário já guardado para quem organiza."""
        horarios = [(momento(data, s.inicio), momento(data, s.fim)) for data in datas_da_sessao(self.hoje, s)]
        inicio, fim = next((h for h in horarios if self.livre(s.organizador, *h)), horarios[0])
        self.reservar(s.organizador, inicio, fim)
        return inicio, fim

    def montar_mesa(self, loja, jogos, s, inicio, fim):
        """A mesa, ainda por gravar. As inscrições dela vão para `self.inscricoes`."""
        organizador = self.usuarios[s.organizador]

        mesa = Mesa(
            loja=loja, jogo=jogos[s.jogo], organizador=organizador, titulo=s.titulo,
            descricao=s.descricao, inicio=inicio, fim=fim, vagas=s.vagas, nivel=s.nivel,
            status=Mesa.Status.CANCELADA if s.cancelada else Mesa.Status.ABERTA,
        )
        self.conferir(mesa, 'loja', 'jogo', 'organizador')
        if endereco := self.enderecos.get((organizador.pk, inicio)):
            mesa.pk, mesa.checkin_token = endereco
        mesa.destaque = s.destaque

        pessoas = self.escolher_jogadores(s, inicio, fim)
        # Horários de inscrição: antes da mesa (e antes de agora); a espera entrou por último.
        limite = min(inicio, self.agora)
        horarios = sorted(limite - timedelta(hours=self.sorteio.uniform(2, 120)) for _ in pessoas)
        presentes = s.confirmados - s.faltas
        for i, (username, entrou_em) in enumerate(zip(pessoas, horarios)):
            confirmado = i < s.confirmados
            fez_checkin = confirmado and s.semanas_atras > 0 and i < presentes
            if fez_checkin:
                self.visitas[username] += 1
                self.jogou[s.jogo][username] += 1
            inscricao = Inscricao(
                mesa=mesa, usuario=self.usuarios[username], entrou_em=entrou_em,
                status=Inscricao.Status.CONFIRMADO if confirmado else Inscricao.Status.ESPERA,
                checkin_em=inicio + timedelta(minutes=self.sorteio.randint(-25, 10)) if fez_checkin else None,
                origem=self.por_onde_veio(s),
            )
            self.conferir(inscricao, 'mesa', 'usuario')
            self.inscricoes.append(inscricao)
        return mesa

    def por_onde_veio(self, s):
        """O grupo fixo combina pelo link; quem é novo quase sempre acha a mesa no site."""
        no_site = 0 if s.grupo else 0.8 if s.publico == 'novos' else 0.5
        return Inscricao.Origem.AGENDA if self.caminhos.random() < no_site else Inscricao.Origem.LINK

    # --- Regra "uma pessoa, um lugar por horário" ---

    def livre(self, username, inicio, fim):
        return all(fim <= i or inicio >= f for i, f in self.ocupado.get(username, []))

    def reservar(self, username, inicio, fim):
        if not self.livre(username, inicio, fim):
            raise CommandError(f'{username} estaria em duas mesas ao mesmo tempo ({inicio:%d/%m %H:%M}).')
        self.ocupado.setdefault(username, []).append((inicio, fim))

    def escolher_jogadores(self, s, inicio, fim):
        """Confirmados + espera, livres no horário. Grupos fixos repetem as pessoas."""
        total = s.confirmados + s.espera
        if s.grupo and s.grupo in self.grupos:
            pessoas = self.grupos[s.grupo][:total]
        else:
            livres = [u for u, *_ in JOGADORES if self.livre(u, inicio, fim)]
            self.sorteio.shuffle(livres)
            # A ordem é estável: depois do sorteio, o perfil do público decide quem vem primeiro.
            if s.publico == 'novos':
                livres.sort(key=lambda u: self.visitas[u] > 0)
            elif s.publico == 'voltam':  # quem já veio, sorteado entre si (sem premiar quem veio mais)
                livres.sort(key=lambda u: self.visitas[u] == 0)
            elif s.publico == 'fieis':
                livres.sort(key=lambda u: -self.jogou[s.jogo][u])
            if len(livres) < total:
                raise CommandError(f'Faltam jogadores livres para "{s.titulo}".')
            pessoas = livres[:total]
            if s.grupo:
                self.grupos[s.grupo] = pessoas
        for username in pessoas:
            self.reservar(username, inicio, fim)
        return pessoas

    # --- Saída ---

    def resumo(self, loja, mesas):
        futuras = [m for m in mesas if m.inicio > self.agora]
        self.stdout.write(self.style.SUCCESS(
            f'Loja "{loja}" pronta: {loja.lugares} lugares, {reais(loja.preco_hora)}/h por mesa.'
        ))
        self.stdout.write(
            f'  {len(JOGOS)} jogos, {len(self.usuarios)} usuários de demo (sem senha), '
            f'{len(futuras)} mesas nos próximos 7 dias, {len(mesas) - len(futuras)} no histórico, '
            f'{loja.eventos.count()} eventos.'
        )
        destaque = next((m for m in mesas if m.destaque), None)
        if not destaque:  # a equipe fechou o dia dela
            return
        quando = timezone.localtime(destaque.inicio)
        self.stdout.write(
            f'  Mesa da história: "{destaque}" em {quando:%d/%m} às {quando:%H:%M}, '
            f'{destaque.vagas_restantes} vagas, {reais(destaque.custo_por_pessoa(entrando=True))} por pessoa.'
        )
