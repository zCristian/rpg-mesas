"""Cria os dados da demo: a loja Dalaran com agenda, jogadores e histórico.

    python manage.py seed_demo             # primeira vez
    python manage.py seed_demo --recriar   # gera a agenda de novo (datas de hoje)
    python manage.py seed_demo --se-vazio  # só cria se a loja demo estiver vazia
                                           # (usado a cada início do servidor; ver bin/iniciar.sh)

As datas são relativas a hoje: rode com --recriar perto da apresentação para
a agenda ficar "desta semana". A programação segue a história da nota
"08 - Demo para apresentação": a mesa de Tormenta na quinta à noite com 2
vagas e R$16 por pessoa, uma mesa lotada com lista de espera e duas semanas
de histórico (check-ins e faltas) para o painel da loja.

Pode rodar em produção: os usuários da demo não têm senha (ninguém entra
com eles) e só os dados da loja demo são apagados, e só com --recriar.
"""

import random
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from mesas.models import EventoLoja, Inscricao, Jogo, Loja, LojaMembro, Mesa
from mesas.services import pico_de_ocupacao

LOJA = {
    'slug': 'dalaran',
    'nome': 'Dalaran Games',
    'endereco': 'Endereço de demonstração',
    'cidade': 'Joinville',
    'lugares': 20,
    'modelo_cobranca': Loja.ModeloCobranca.HORA_MESA,
    'preco_hora': Decimal('20.00'),
    'demonstracao': True,  # aviso nas páginas e fora do Google: a agenda é inventada
}

JOGOS = [  # slug, nome, tipo, variados (a mesa escolhe o jogo na hora)
    ('tormenta20', 'Tormenta20', Jogo.Tipo.RPG, False),
    ('dnd-5e', 'Dungeons & Dragons 5e', Jogo.Tipo.RPG, False),
    ('ordem-paranormal', 'Ordem Paranormal', Jogo.Tipo.RPG, False),
    ('catan', 'Catan', Jogo.Tipo.TABULEIRO, False),
    ('terraforming-mars', 'Terraforming Mars', Jogo.Tipo.TABULEIRO, False),
    ('tabuleiro-variados', 'Jogos de tabuleiro variados', Jogo.Tipo.TABULEIRO, True),
]

EQUIPE = ('equipe.dalaran', 'Equipe', 'Dalaran')
ORGANIZADORES = [
    ('bruno.almeida', 'Bruno', 'Almeida'),    # mestre de Tormenta
    ('camila.rocha', 'Camila', 'Rocha'),      # mestra de Ordem Paranormal
    ('diego.martins', 'Diego', 'Martins'),    # mestre de D&D
    ('larissa.costa', 'Larissa', 'Costa'),    # organiza as mesas de tabuleiro
]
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
]

DIAS = {'seg': 0, 'ter': 1, 'qua': 2, 'qui': 3, 'sex': 4, 'sab': 5, 'dom': 6}


@dataclass
class Sessao:
    dia: str                # 'qui'
    semanas_atras: int      # 0 = próximos 7 dias; 1 e 2 = semanas passadas
    inicio: str             # '19:00'
    fim: str                # '23:00'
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


PROGRAMACAO = [
    # --- Próximos 7 dias: a agenda que a demo mostra ---
    Sessao('qui', 0, '19:00', '23:00', 'tormenta20', 'Tormenta20: one-shot para iniciantes',
           'bruno.almeida', vagas=4, confirmados=2, nivel=Mesa.Nivel.INICIANTE, destaque=True,
           descricao='Aventura curta para conhecer o sistema. Fichas prontas: é só chegar.'),
    Sessao('qui', 0, '19:00', '22:00', 'catan', 'Catan com regras explicadas',
           'larissa.costa', vagas=3, confirmados=1, nivel=Mesa.Nivel.INICIANTE,
           descricao='Partida tranquila; as regras são explicadas antes de começar.'),
    Sessao('sex', 0, '20:00', '23:30', 'ordem-paranormal', 'Ordem Paranormal: o sítio abandonado',
           'camila.rocha', vagas=5, confirmados=5, espera=2,
           descricao='Investigação com clima de terror. Personagens prontos disponíveis.'),
    Sessao('sab', 0, '15:00', '19:00', 'terraforming-mars', 'Terraforming Mars: partida completa',
           'larissa.costa', vagas=3, confirmados=2, nivel=Mesa.Nivel.EXPERIENTE,
           descricao='Para quem já conhece o jogo. Com as expansões básicas.'),
    Sessao('sab', 0, '19:00', '23:00', 'dnd-5e', 'D&D: início de nova campanha',
           'diego.martins', vagas=5, confirmados=3,
           descricao='Sessão zero e primeira aventura. Quem gostar, continua toda semana.'),
    Sessao('dom', 0, '15:00', '18:00', 'tabuleiro-variados', 'Tarde de jogos de tabuleiro',
           'larissa.costa', vagas=7, confirmados=4,
           descricao='Vários jogos leves; a mesa escolhe na hora.'),
    Sessao('ter', 0, '19:00', '23:00', 'dnd-5e', 'D&D: campanha de terça (sessão 4)',
           'diego.martins', vagas=4, confirmados=4, grupo='campanha-terca'),

    # --- Semana passada ---
    Sessao('ter', 1, '19:00', '23:00', 'dnd-5e', 'D&D: campanha de terça (sessão 3)',
           'diego.martins', vagas=4, confirmados=4, grupo='campanha-terca'),
    Sessao('qui', 1, '19:00', '23:00', 'tormenta20', 'Tormenta20: o resgate na estrada',
           'bruno.almeida', vagas=4, confirmados=4, faltas=1),
    Sessao('sex', 1, '20:00', '23:30', 'ordem-paranormal', 'Ordem Paranormal: sinais no rádio',
           'camila.rocha', vagas=5, confirmados=5),
    Sessao('sab', 1, '15:00', '19:00', 'terraforming-mars', 'Terraforming Mars: partida completa',
           'larissa.costa', vagas=3, confirmados=3),
    Sessao('dom', 1, '15:00', '18:00', 'tabuleiro-variados', 'Tarde de jogos de tabuleiro',
           'larissa.costa', vagas=7, confirmados=6, faltas=1),

    # --- Duas semanas atrás ---
    Sessao('ter', 2, '19:00', '23:00', 'dnd-5e', 'D&D: campanha de terça (sessão 2)',
           'diego.martins', vagas=4, confirmados=4, faltas=1, grupo='campanha-terca'),
    Sessao('qui', 2, '19:00', '23:00', 'tormenta20', 'Tormenta20: a taverna do anão',
           'bruno.almeida', vagas=4, confirmados=3),
    Sessao('sex', 2, '20:00', '23:30', 'ordem-paranormal', 'Ordem Paranormal: o primeiro caso',
           'camila.rocha', vagas=5, confirmados=4, faltas=1),
    Sessao('sab', 2, '14:00', '17:00', 'catan', 'Catan à tarde',  # ninguém veio: não realizada
           'larissa.costa', vagas=3, confirmados=1, faltas=1),
    Sessao('dom', 2, '15:00', '18:00', 'tabuleiro-variados', 'Tarde de jogos de tabuleiro',
           'larissa.costa', vagas=7, confirmados=0, cancelada=True),
]

EVENTOS = [  # sempre nos próximos 7 dias
    Evento('sab', '14:00', '18:00', 'Torneio de Catan', lugares=12,
           descricao='Inscrições no balcão.'),
    Evento('qua', '18:00', '22:00', 'Noite de lançamentos', lugares=0,
           descricao='Demonstração de jogos novos da loja.'),
]


def data_da_sessao(hoje, dia, semanas_atras):
    """Próxima `dia` (de amanhã a daqui 7 dias) ou a de N semanas atrás."""
    alvo = DIAS[dia]
    if semanas_atras == 0:
        return hoje + timedelta(days=(alvo - hoje.weekday()) % 7 or 7)
    dias_atras = (hoje.weekday() - alvo) % 7 or 7
    return hoje - timedelta(days=dias_atras + 7 * (semanas_atras - 1))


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
            help='Apaga as mesas e eventos da loja demo e gera tudo de novo, com datas de hoje.',
        )
        modo.add_argument(
            '--se-vazio', action='store_true',
            help='Só cria se a loja demo ainda não tiver mesas nem eventos; senão, não mexe em nada.',
        )

    @transaction.atomic
    def handle(self, *args, recriar=False, se_vazio=False, **options):
        if se_vazio:
            loja = Loja.objects.filter(slug=LOJA['slug']).first()
            if loja and (loja.mesas.exists() or loja.eventos.exists()):
                # Não toca nem na loja: a equipe pode ter mudado lugares ou preço no admin.
                self.stdout.write('Loja demo já tem dados; nada a fazer.')
                return

        self.agora = timezone.now()
        self.hoje = timezone.localdate()
        self.sorteio = random.Random(2026)  # sempre os mesmos "sorteios"
        self.ocupado = {}                   # username -> [(inicio, fim)] (uma pessoa, um lugar)
        self.grupos = {}

        loja = self.preparar_loja(recriar)
        jogos = self.criar_jogos()
        self.usuarios = self.criar_usuarios(loja)

        # Eventos primeiro: na vida real são marcados antes das mesas.
        for evento in EVENTOS:
            self.criar_evento(loja, evento)
        mesas = [self.criar_mesa(loja, jogos, s) for s in sorted(
            PROGRAMACAO, key=lambda s: momento(data_da_sessao(self.hoje, s.dia, s.semanas_atras), s.inicio)
        )]

        # Rede de segurança: a programação acima não pode furar a capacidade.
        pico = pico_de_ocupacao(loja, min(m.inicio for m in mesas))
        if pico.lugares > loja.lugares:
            raise CommandError(f'A programação passa da capacidade da loja: {pico}')

        self.resumo(loja, mesas)

    # --- Etapas ---

    def preparar_loja(self, recriar):
        dados = {k: v for k, v in LOJA.items() if k != 'slug'}
        loja, _ = Loja.objects.update_or_create(slug=LOJA['slug'], defaults=dados)
        n_mesas, n_eventos = loja.mesas.count(), loja.eventos.count()
        if n_mesas or n_eventos:
            if not recriar:
                raise CommandError(
                    f'A loja demo já tem {n_mesas} mesas e {n_eventos} eventos. '
                    'Use --recriar para apagá-los e gerar tudo de novo (com as datas de hoje).'
                )
            loja.eventos.all().delete()
            loja.mesas.all().delete()  # as inscrições vão junto (CASCADE)
        return loja

    def criar_jogos(self):
        return {
            slug: Jogo.objects.update_or_create(slug=slug, defaults={'nome': nome, 'tipo': tipo, 'variados': variados})[0]
            for slug, nome, tipo, variados in JOGOS
        }

    def criar_usuarios(self, loja):
        User = get_user_model()
        usuarios = {}
        for username, nome, sobrenome in [EQUIPE, *ORGANIZADORES, *JOGADORES]:
            usuario, criado = User.objects.get_or_create(username=username, defaults={
                'first_name': nome, 'last_name': sobrenome, 'email': f'{username}@example.com',
            })
            if criado:
                usuario.set_unusable_password()  # ninguém entra com usuário de demo
                usuario.save()
            usuarios[username] = usuario
        LojaMembro.objects.get_or_create(
            loja=loja, usuario=usuarios[EQUIPE[0]], defaults={'papel': LojaMembro.Papel.DONO}
        )
        return usuarios

    def criar_evento(self, loja, e):
        data = data_da_sessao(self.hoje, e.dia, 0)
        evento = EventoLoja(loja=loja, titulo=e.titulo, descricao=e.descricao, lugares=e.lugares,
                            inicio=momento(data, e.inicio), fim=momento(data, e.fim))
        evento.full_clean()
        evento.save()

    def criar_mesa(self, loja, jogos, s):
        data = data_da_sessao(self.hoje, s.dia, s.semanas_atras)
        inicio, fim = momento(data, s.inicio), momento(data, s.fim)
        organizador = self.usuarios[s.organizador]
        self.reservar(s.organizador, inicio, fim)

        mesa = Mesa(
            loja=loja, jogo=jogos[s.jogo], organizador=organizador, titulo=s.titulo,
            descricao=s.descricao, inicio=inicio, fim=fim, vagas=s.vagas, nivel=s.nivel,
            status=Mesa.Status.CANCELADA if s.cancelada else Mesa.Status.ABERTA,
        )
        mesa.full_clean()
        mesa.save()
        mesa.destaque = s.destaque

        pessoas = self.escolher_jogadores(s, inicio, fim)
        # Horários de inscrição: antes da mesa (e antes de agora); a espera entrou por último.
        limite = min(inicio, self.agora)
        horarios = sorted(limite - timedelta(hours=self.sorteio.uniform(2, 120)) for _ in pessoas)
        presentes = s.confirmados - s.faltas
        for i, (username, entrou_em) in enumerate(zip(pessoas, horarios)):
            confirmado = i < s.confirmados
            fez_checkin = confirmado and s.semanas_atras > 0 and i < presentes
            inscricao = Inscricao(
                mesa=mesa, usuario=self.usuarios[username], entrou_em=entrou_em,
                status=Inscricao.Status.CONFIRMADO if confirmado else Inscricao.Status.ESPERA,
                checkin_em=inicio + timedelta(minutes=self.sorteio.randint(-25, 10)) if fez_checkin else None,
            )
            inscricao.full_clean()
            inscricao.save()
        return mesa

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
        destaque = next(m for m in mesas if m.destaque)
        quando = timezone.localtime(destaque.inicio)
        self.stdout.write(self.style.SUCCESS(
            f'Loja "{loja}" pronta: {loja.lugares} lugares, {reais(loja.preco_hora)}/h por mesa.'
        ))
        self.stdout.write(
            f'  {len(JOGOS)} jogos, {len(self.usuarios)} usuários de demo (sem senha), '
            f'{len(futuras)} mesas nos próximos 7 dias, {len(mesas) - len(futuras)} no histórico, '
            f'{len(EVENTOS)} eventos.'
        )
        self.stdout.write(
            f'  Mesa da história: "{destaque}" em {quando:%d/%m} às {quando:%H:%M}, '
            f'{destaque.vagas_restantes} vagas, {reais(destaque.custo_por_pessoa())} por pessoa.'
        )
