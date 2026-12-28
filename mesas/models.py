"""Modelos do app mesas.

Desenho completo (glossário, regras e quem garante cada uma) na nota
"10 - Modelos de dados" do vault. Resumo:

- A capacidade é da Loja (`lugares`): quantas pessoas ela recebe pelo app
  ao mesmo tempo. Cada Mesa aberta ocupa 1 (organizador) + confirmados; cada
  EventoLoja ocupa os seus `lugares`.
- "Mesa" é uma sessão de jogo, não o móvel.
- Quando a loja abre: HorarioDaSemana e DataDiferente (o cálculo é do horarios.py).
- Aqui ficam só os dados, as regras de uma linha só (`clean()` e constraints)
  e cálculos sem efeito colateral. Regras que olham outras linhas ou mudam
  estado (entrar, sair, lista de espera, check-in) ficam em services.py.
"""

import math
import secrets
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import urlencode

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Count, F, Q
from django.urls import reverse
from django.utils import timezone

# Janelas de tempo, contadas a partir do início da mesa (como o check-in das
# aulas da academia). Se cada loja quiser as suas, viram campos da Loja.
JANELA_CHECKIN = timedelta(minutes=30)  # check-in abre 30 min antes
TRAVA_SAIDA = timedelta(minutes=30)  # 30 min antes, confirmado não sai mais

CENTAVO = Decimal('0.01')


def intervalo_no_dia(data, das, as_):
    """(início, fim) no fuso da loja. Fecha na mesma hora ou antes de abrir: é no dia seguinte (18h às 2h)."""
    fim = data + timedelta(days=1) if as_ <= das else data
    return timezone.make_aware(datetime.combine(data, das)), timezone.make_aware(datetime.combine(fim, as_))


class IntervaloQuerySet(models.QuerySet):
    """Consultas comuns a quem tem `inicio` e `fim` (Mesa e EventoLoja)."""

    def no_intervalo(self, inicio, fim=None):
        """Itens que se cruzam com o intervalo semiaberto [inicio, fim).

        Quem acaba exatamente em `inicio` (ou começa exatamente em `fim`)
        não conta: a mesa das 19h–21h não cruza com a das 21h–23h.
        Sem `fim`, o intervalo não tem limite: tudo que termina depois de `inicio`.
        """
        consulta = self.filter(fim__gt=inicio)
        if fim is not None:
            consulta = consulta.filter(inicio__lt=fim)
        return consulta


class MesaQuerySet(IntervaloQuerySet):
    def abertas(self):
        return self.filter(status=Mesa.Status.ABERTA)

    def com_contagens(self):
        """Conta confirmados e espera na mesma consulta (n_confirmados, n_espera).

        Sem isso, uma lista de mesas faz uma consulta por mesa para cada
        contagem. As propriedades `confirmados` e `na_espera` usam estes
        números quando existem.
        """
        return self.annotate(
            n_confirmados=Count('inscricoes', filter=Q(inscricoes__status=Inscricao.Status.CONFIRMADO)),
            n_espera=Count('inscricoes', filter=Q(inscricoes__status=Inscricao.Status.ESPERA)),
        )


class Loja(models.Model):
    class ModeloCobranca(models.TextChoices):
        HORA_MESA = 'hora_mesa', 'Por hora de mesa'
        ENTRADA = 'entrada', 'Entrada por pessoa'
        CONSUMO = 'consumo', 'Só consumo'

    nome = models.CharField(max_length=100)
    slug = models.SlugField(unique=True, help_text='Usado no endereço da loja: /l/<slug>/.')
    endereco = models.CharField('endereço', max_length=200)
    cidade = models.CharField(max_length=100)
    instagram = models.CharField(max_length=30, blank=True, help_text='Só o usuário, sem @.')
    lugares = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1)],
        help_text='Quantas pessoas a loja recebe pelo app ao mesmo tempo.',
    )
    modelo_cobranca = models.CharField(
        'modelo de cobrança', max_length=10, choices=ModeloCobranca
    )
    preco_hora = models.DecimalField(
        'preço por hora', max_digits=7, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(0)],
        help_text='Por mesa/grupo. Obrigatório na cobrança por hora de mesa.',
    )
    preco_entrada = models.DecimalField(
        'preço da entrada', max_digits=7, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(0)],
        help_text='Por pessoa. Obrigatório na cobrança por entrada.',
    )
    demonstracao = models.BooleanField(
        'demonstração', default=False,
        help_text=(
            'Mesas fictícias, para apresentar o app: as páginas mostram um aviso '
            'e ficam fora dos buscadores (Google).'
        ),
    )
    demo_renovada_em = models.DateField(
        'demonstração renovada em', null=True, blank=True, editable=False,
        help_text='O dia em que a agenda de exemplo foi gerada. Ela se renova sozinha, na primeira visita de cada dia.',
    )

    class Meta:
        ordering = ['nome']
        constraints = [
            # Constraints não enxergam o TextChoices de dentro da classe
            # (regra de escopo do Python), por isso os valores vão literais.
            models.CheckConstraint(
                condition=~Q(modelo_cobranca='hora_mesa') | Q(preco_hora__isnull=False),
                name='loja_hora_mesa_exige_preco_hora',
                violation_error_message='Informe o preço por hora para a cobrança por hora de mesa.',
            ),
            models.CheckConstraint(
                condition=~Q(modelo_cobranca='entrada') | Q(preco_entrada__isnull=False),
                name='loja_entrada_exige_preco_entrada',
                violation_error_message='Informe o preço da entrada para a cobrança por entrada.',
            ),
        ]

    def __str__(self):
        return self.nome

    @property
    def link_do_mapa(self):
        """O Google Maps com a loja como destino. O nome vai junto: ele acha a loja mesmo com "fundos" no endereço."""
        destino = f'{self.nome}, {self.endereco}, {self.cidade}'
        return 'https://www.google.com/maps/dir/?' + urlencode({'api': 1, 'destination': destino})

    def get_absolute_url(self):
        # Convenção do Django: o admin usa este método no botão "Ver no site".
        return reverse('mesas:loja', kwargs={'slug': self.slug})

    def e_da_equipe(self, usuario):
        """A pessoa é da equipe da loja (LojaMembro) ou administra o site?

        A equipe vê o painel da loja, pode cancelar qualquer mesa dela e é a
        única que vê o QR do check-in: assim a presença é confirmada na loja.
        """
        if not usuario.is_authenticated:
            return False
        return usuario.is_superuser or self.membros.filter(usuario=usuario).exists()

    def e_dono(self, usuario):
        """Só o dono muda a semana normal; a equipe toda fecha datas e cancela mesas (2026-12-25)."""
        if not usuario.is_authenticated:
            return False
        return usuario.is_superuser or self.membros.filter(usuario=usuario, papel=LojaMembro.Papel.DONO).exists()


class LojaMembro(models.Model):
    """Pessoa da equipe da loja: o que ela pode fazer está em Loja.e_da_equipe.

    Não é preciso ser membro para criar mesa: qualquer usuário pode organizar.
    """

    class Papel(models.TextChoices):
        DONO = 'dono', 'Dono'
        EQUIPE = 'equipe', 'Equipe'

    loja = models.ForeignKey(Loja, on_delete=models.CASCADE, related_name='membros')
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='vinculos_loja'
    )
    papel = models.CharField(max_length=10, choices=Papel, default=Papel.EQUIPE)

    class Meta:
        verbose_name = 'membro da loja'
        verbose_name_plural = 'membros da loja'
        constraints = [
            models.UniqueConstraint(
                fields=['loja', 'usuario'],
                name='lojamembro_unico',
                violation_error_message='Esta pessoa já faz parte da equipe desta loja.',
            ),
        ]

    def __str__(self):
        return f'{self.usuario} ({self.get_papel_display()}, {self.loja})'


class HorarioDaSemana(models.Model):
    """Quando a loja abre num dia da semana normal. O dia sem linha é um dia fechado.

    A loja sem nenhuma linha não tem limite de horário (horarios.Expediente).
    """

    class Dia(models.IntegerChoices):  # como o date.weekday()
        SEGUNDA = 0, 'Segunda'
        TERCA = 1, 'Terça'
        QUARTA = 2, 'Quarta'
        QUINTA = 3, 'Quinta'
        SEXTA = 4, 'Sexta'
        SABADO = 5, 'Sábado'
        DOMINGO = 6, 'Domingo'

    loja = models.ForeignKey(Loja, on_delete=models.CASCADE, related_name='horarios')
    dia = models.PositiveSmallIntegerField(choices=Dia)
    abre = models.TimeField()
    fecha = models.TimeField(help_text='Antes da hora de abrir: fecha no dia seguinte.')

    class Meta:
        verbose_name = 'horário da semana'
        verbose_name_plural = 'horários da semana'
        ordering = ['dia']
        constraints = [
            models.UniqueConstraint(fields=['loja', 'dia'], name='horario_um_por_dia'),
            models.CheckConstraint(
                condition=~Q(abre=F('fecha')), name='horario_abre_e_fecha_diferentes',
                violation_error_message='A loja precisa fechar em outra hora.',
            ),
        ]

    def __str__(self):
        return f'{self.get_dia_display()}, {self.abre:%H:%M} às {self.fecha:%H:%M}'


class DataDiferente(models.Model):
    """Um dia, ou vários seguidos, em que a loja não segue a semana normal.

    Quando duas se cruzam, a cadastrada por último muda o que havia
    (horarios.Expediente).
    """

    class Tipo(models.TextChoices):
        FECHADA = 'fechada', 'Fechada o dia todo'
        PARTE = 'parte', 'Fechada uma parte'
        OUTRO = 'outro', 'Aberta em outro horário'

    loja = models.ForeignKey(Loja, on_delete=models.CASCADE, related_name='datas_diferentes')
    tipo = models.CharField('a loja fica', max_length=10, choices=Tipo, default=Tipo.FECHADA)
    de = models.DateField()
    ate = models.DateField('até')
    das = models.TimeField(null=True, blank=True)
    as_horas = models.TimeField('às', null=True, blank=True)
    motivo = models.CharField(max_length=40, blank=True, help_text='Aparece na agenda.')
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'data diferente'
        verbose_name_plural = 'datas diferentes'
        ordering = ['de', 'criado_em']
        constraints = [
            models.CheckConstraint(
                condition=Q(ate__gte=F('de')), name='data_diferente_ate_depois_de',
                violation_error_message='A última data precisa ser igual ou depois da primeira.',
            ),
            models.CheckConstraint(
                condition=Q(tipo='fechada') | (Q(das__isnull=False, as_horas__isnull=False) & ~Q(das=F('as_horas'))),
                name='data_diferente_exige_horas',
                violation_error_message='Informe o horário.',
            ),
        ]

    def __str__(self):
        return f'{self.get_tipo_display()}, de {self.de:%d/%m/%Y} a {self.ate:%d/%m/%Y}'

    def intervalo(self, data):
        """O horário fechado (PARTE) ou aberto (OUTRO) naquele dia."""
        return intervalo_no_dia(data, self.das, self.as_horas)

    def atinge(self, mesa):
        """A mesa não cabe mais com esta mudança? É a que cruza o que fecha, ou sobra do novo horário."""
        data = timezone.localdate(mesa.inicio)
        if not self.de <= data <= self.ate:
            return False
        if self.tipo == self.Tipo.FECHADA:
            return True
        das, as_ = self.intervalo(data)
        if self.tipo == self.Tipo.PARTE:
            return mesa.inicio < as_ and mesa.fim > das
        return mesa.inicio < das or mesa.fim > as_


def conferir_tags(tags):
    """Só tags da lista, sem repetir, e até Jogo.MAXIMO_DE_TAGS. Função à parte: as migrações a importam."""
    if not isinstance(tags, list) or len(set(tags)) != len(tags) or not set(tags) <= set(Jogo.Tag.values):
        raise ValidationError('Escolha as tags da lista.', code='tag_desconhecida')
    if len(tags) > Jogo.MAXIMO_DE_TAGS:
        raise ValidationError(f'Escolha até {Jogo.MAXIMO_DE_TAGS}.', code='tags_demais')


class Jogo(models.Model):
    """Catálogo global e curto: nome, tipo, uma frase e tags, nunca conteúdo de regras.

    A descrição e as tags valem para todas as lojas (2026-12-28): quem escreve é o
    site, e uma loja só completa o que está em branco (acervo.completar). A frase
    é nossa, e não a da editora, que tem direito autoral.

    Para noites de tabuleiro com troca livre de jogo, use o item genérico
    "Jogos de tabuleiro variados" (`variados`).
    """

    class Tipo(models.TextChoices):
        RPG = 'rpg', 'RPG'
        TABULEIRO = 'tabuleiro', 'Tabuleiro'

    class Tag(models.TextChoices):
        ESTRATEGIA = 'estrategia', 'Estratégia'
        CASUAL = 'casual', 'Casual'
        PARTY = 'party', 'Party game'
        COOPERATIVO = 'cooperativo', 'Cooperativo'
        BLEFE = 'blefe', 'Blefe'

    MAXIMO_DE_TAGS = 2

    nome = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(unique=True)
    tipo = models.CharField(max_length=10, choices=Tipo)
    variados = models.BooleanField(
        'vários jogos', default=False,
        help_text='A mesa escolhe o jogo na hora (ex.: "Jogos de tabuleiro variados"). Como o app não '
                  'sabe que jogo saiu da prateleira, o painel deixa este item fora dos sinais de exemplar.',
    )

    descricao = models.CharField(
        'descrição', max_length=100, blank=True, default='', db_default='',
        help_text='Uma frase nossa, de até 100 caracteres. Não copie a da caixa.')
    tags = models.JSONField(default=list, blank=True, validators=[conferir_tags])

    sugerido = models.BooleanField(
        'escrito por um jogador', default=False, db_default=False,
        help_text='Veio de "Eu levo o jogo". Não aparece nas sugestões de criar mesa até a equipe pôr no acervo ou desmarcar aqui.',
    )

    class Meta:
        ordering = ['nome']

    def __str__(self):
        return self.nome

    @property
    def nomes_das_tags(self):
        return [self.Tag(tag).label for tag in self.tags if tag in self.Tag.values]


class JogoDaLoja(models.Model):
    """Um jogo do acervo da loja: as cópias e a ficha (2026-12-25).

    A ficha (pessoas, tempo, dificuldade) fica aqui, e não no Jogo, porque quem
    a preenche é a equipe de cada loja, e uma não deve mudar a da outra.
    """

    class Dificuldade(models.TextChoices):
        LEVE = 'leve', 'Leve'
        MEDIO_LEVE = 'medio-leve', 'Médio-leve'
        MEDIO = 'medio', 'Médio'
        MEDIO_PESADO = 'medio-pesado', 'Médio-pesado'
        PESADO = 'pesado', 'Pesado'

    FACEIS = (Dificuldade.LEVE, Dificuldade.MEDIO_LEVE)

    loja = models.ForeignKey(Loja, on_delete=models.CASCADE, related_name='acervo')
    jogo = models.ForeignKey(Jogo, on_delete=models.PROTECT, related_name='nas_lojas')
    copias = models.PositiveSmallIntegerField('cópias', default=1, validators=[MinValueValidator(1)])
    na_estante = models.BooleanField(default=True, help_text='Desmarcado: falta peça, emprestado... Fica fora das buscas.')
    pessoas_de = models.PositiveSmallIntegerField('pessoas, de', null=True, blank=True, validators=[MinValueValidator(1)])
    pessoas_ate = models.PositiveSmallIntegerField('até', null=True, blank=True, validators=[MinValueValidator(1)])
    minutos = models.PositiveSmallIntegerField('minutos de jogo', null=True, blank=True, validators=[MinValueValidator(1)])
    dificuldade = models.CharField(max_length=12, choices=Dificuldade, blank=True, default='')

    class Meta:
        ordering = ['jogo__nome']
        verbose_name = 'jogo do acervo'
        verbose_name_plural = 'acervo'
        constraints = [models.UniqueConstraint(fields=['loja', 'jogo'], name='acervo_um_por_jogo')]

    def __str__(self):
        return self.jogo.nome

    def clean(self):
        if self.pessoas_de and self.pessoas_ate and self.pessoas_de > self.pessoas_ate:
            raise ValidationError({'pessoas_ate': 'Precisa ser igual ou maior que o mínimo.'})

    @property
    def duracao(self):
        return timedelta(minutes=self.minutos or 0)

    @property
    def facil(self):
        return self.dificuldade in self.FACEIS

    @property
    def para_quem(self):
        if not self.dificuldade:
            return ''
        if self.facil:
            return 'Fácil de aprender'
        return 'Pede alguma prática' if self.dificuldade == self.Dificuldade.MEDIO else 'Para quem já joga'


def gerar_checkin_token():
    """Token aleatório que vai no QR code da mesa (22 caracteres, seguro para URL).

    Fica fora da classe porque o `default` de um campo precisa ser uma
    função que as migrações consigam importar pelo nome.
    """
    return secrets.token_urlsafe(16)


class Mesa(models.Model):
    """Uma sessão de jogo marcada numa loja."""

    class Nivel(models.TextChoices):
        INICIANTE = 'iniciante', 'Iniciantes'
        TODOS = 'todos', 'Todos os níveis'
        EXPERIENTE = 'experiente', 'Experientes'

    class Status(models.TextChoices):
        # Só o que é decisão de alguém. Lotada, travada, encerrada e
        # realizada são calculadas pelos métodos abaixo.
        ABERTA = 'aberta', 'Aberta'
        CANCELADA = 'cancelada', 'Cancelada'

    loja = models.ForeignKey(Loja, on_delete=models.PROTECT, related_name='mesas')
    jogo = models.ForeignKey(Jogo, on_delete=models.PROTECT, related_name='mesas')
    organizador = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='mesas_organizadas',
        help_text='Quem criou a mesa. Não ocupa vaga de jogador, mas ocupa um lugar da loja.',
    )
    titulo = models.CharField('título', max_length=100)
    descricao = models.TextField('descrição', blank=True)
    inicio = models.DateTimeField('início')
    fim = models.DateTimeField()
    vagas = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1)],
        help_text='Quantos jogadores a mesa aceita, sem contar o organizador.',
    )
    nivel = models.CharField('nível', max_length=10, choices=Nivel, default=Nivel.TODOS)
    leva_o_jogo = models.BooleanField(
        'quem organiza leva o jogo', default=False, db_default=False,
        help_text='O jogo não sai da estante da loja, então não conta nas cópias.',
    )
    status = models.CharField(max_length=10, choices=Status, default=Status.ABERTA)
    cancelada_pela_loja = models.BooleanField(
        default=False,
        help_text='Quem cancelou foi a equipe da loja, e não quem organiza. A página da mesa conta isso.',
    )
    # db_default: durante uma publicação, a versão anterior do site ainda cria mesas, sem conhecer esta coluna.
    motivo_do_cancelamento = models.CharField(
        max_length=40, blank=True, default='', db_default='', help_text='O que a loja escreveu ao fechar.',
    )
    checkin_token = models.CharField(
        max_length=32, unique=True, default=gerar_checkin_token, editable=False
    )
    # Os avisos pelo relógio que já saíram (avisos.py): cada um sai uma vez só.
    lembrete_em = models.DateTimeField(null=True, blank=True, editable=False)
    checkin_avisado_em = models.DateTimeField(null=True, blank=True, editable=False)
    criado_em = models.DateTimeField(auto_now_add=True)

    objects = MesaQuerySet.as_manager()

    class Meta:
        ordering = ['inicio']
        indexes = [models.Index(fields=['loja', 'inicio'])]
        constraints = [
            models.CheckConstraint(
                condition=Q(fim__gt=F('inicio')),
                name='mesa_fim_depois_do_inicio',
                violation_error_message='O fim da mesa precisa ser depois do início.',
            ),
        ]

    def __str__(self):
        return self.titulo

    @property
    def titulo_com_jogo(self):
        """Para onde o jogo não aparece ao lado (WhatsApp, QR, listas): "Tormenta20: A torre do mago".

        Só o título quando ele já diz o jogo ("Catan para quem já joga") ou
        quando o jogo é escolhido na hora ("vários jogos").
        """
        if self.jogo.variados or self.jogo.nome.casefold() in self.titulo.casefold():
            return self.titulo
        return f'{self.jogo.nome}: {self.titulo}'

    def get_absolute_url(self):
        return reverse('mesas:mesa', kwargs={'pk': self.pk})

    def e_cuidada_por(self, usuario):
        """A pessoa organiza a mesa ou é da equipe da loja?

        São elas que podem cancelar a mesa. O QR do check-in é só da equipe
        (Loja.e_da_equipe, decisão de 2026-12-23).
        """
        if not usuario.is_authenticated:
            return False
        return self.organizador_id == usuario.pk or self.loja.e_da_equipe(usuario)

    def acompanhada_por(self, usuario):
        """A pessoa vê quem já chegou? Quem organiza, quem tem lugar e a equipe da loja.

        É só a lista, sem o QR. Quem está de fora ou na lista de espera não vê.
        """
        return self.e_cuidada_por(usuario) or (
            usuario.is_authenticated
            and self.inscricoes.filter(usuario=usuario, status=Inscricao.Status.CONFIRMADO).exists()
        )

    def clean(self):
        # Regra que só olha esta mesa e a sua loja: sozinha, ela precisa caber.
        # (Caber junto com as outras mesas do horário é com o services.py.)
        if self.loja_id and self.vagas and self.vagas + 1 > self.loja.lugares:
            raise ValidationError({
                'vagas': ValidationError(
                    'A loja tem %(lugares)s lugares: cabem até %(maximo)s jogadores, sem contar %(quem)s.',
                    code='vagas_demais',
                    params={'lugares': self.loja.lugares, 'maximo': self.loja.lugares - 1, 'quem': 'quem organiza'},
                ),
            })

    # --- Contagens e cálculos (sem efeito colateral) ---

    @property
    def duracao(self):
        return self.fim - self.inicio

    @property
    def confirmados(self):
        """Quantos jogadores confirmados.

        Usa o `n_confirmados` se a consulta trouxe (`com_contagens()`, o admin
        e `services.ocupantes` trazem); senão, consulta o banco. O número
        anotado é o do momento da consulta: depois de mudar inscrições,
        busque a mesa de novo.
        """
        if hasattr(self, 'n_confirmados'):
            return self.n_confirmados
        return self.inscricoes.filter(status=Inscricao.Status.CONFIRMADO).count()

    @property
    def na_espera(self):
        """Quantas pessoas na lista de espera (mesma regra do `confirmados`)."""
        if hasattr(self, 'n_espera'):
            return self.n_espera
        return self.inscricoes.filter(status=Inscricao.Status.ESPERA).count()

    @property
    def vagas_restantes(self):
        return max(self.vagas - self.confirmados, 0)

    @property
    def lotada(self):
        return self.vagas_restantes == 0

    @property
    def ocupacao(self):
        """Lugares da loja que esta mesa usa: organizador + confirmados."""
        if self.status == self.Status.CANCELADA:
            return 0
        return 1 + self.confirmados

    @property
    def horas_cobradas(self):
        """Horas *iniciadas*: a hora é paga assim que começa (1h01 → 2h; 3h30 → 4h)."""
        # Dividir timedelta por timedelta dá um número (1h01 → 1.016…), e o
        # ceil arredonda para cima (→ 2). Por ser int, multiplica com Decimal
        # sem erro (float não multiplicaria).
        return math.ceil(self.duracao / timedelta(hours=1))

    def custo_por_pessoa(self, entrando=False):
        """Quanto cada pessoa paga com quem está na mesa agora (decisão de 2026-12-23).

        - Quem está nela (organiza ou tem lugar): dividido por quem está nela.
        - Quem está fora, com `entrando`: já contando com ela, que é o que vai pagar se
          entrar. Numa mesa lotada, só entra no lugar de alguém: a conta é a da mesa cheia.

        Ex.: R$20 × 3h = R$60, com quem organiza e 2 jogadores em 4 vagas. Eles pagam
        R$60 ÷ 3 = R$20; quem está de fora vê R$60 ÷ 4 = R$15.
        """
        pessoas = 1 + self.confirmados
        if entrando:
            pessoas = min(pessoas + 1, self.vagas + 1)
        return self.custo_dividido_por(pessoas)

    def custo_dividido_por(self, pessoas):
        """Quanto cada uma das `pessoas` paga, contando quem organiza.

        Depende do modelo de cobrança da loja:
        - hora_mesa: preco_hora × horas cobradas ÷ pessoas.
          Ex.: R$20 × 4h ÷ 5 = R$16,00
          Horas cobradas = horas *iniciadas*, contadas do início da mesa: a
          hora é paga assim que começa. Começou 3h30: a 1ª hora vai até 4h30
          (terminar às 4h30 paga 1h); às 4h31 a 2ª hora começou e é paga.
          Em duração: 1h00 → 1h; 1h01 → 2h; 3h30 → 4h.
        - entrada:   preco_entrada (cada pessoa paga a sua)
        - consumo:   None (não há valor fixo; a página mostra "só consumo")

        Retorna um Decimal com 2 casas (centavos, ROUND_HALF_UP) ou None.
        Testes: mesas/tests/test_custo.py
        """
        modelo = self.loja.modelo_cobranca
        if modelo == Loja.ModeloCobranca.CONSUMO:
            return None
        if modelo == Loja.ModeloCobranca.ENTRADA:
            valor = self.loja.preco_entrada
        else:
            valor = self.loja.preco_hora * self.horas_cobradas / pessoas
        return valor.quantize(CENTAVO, rounding=ROUND_HALF_UP)

    # --- Estados que dependem do relógio ---
    # Recebem `agora` para os testes poderem fixar o horário.

    def travada(self, agora=None):
        """A partir de 30 min antes do início, confirmado não sai mais."""
        agora = agora or timezone.now()
        return agora >= self.inicio - TRAVA_SAIDA

    @property
    def checkin_abre_em(self):
        """Quando o check-in abre: 30 min antes do início (mesa das 19h → 18h30)."""
        return self.inicio - JANELA_CHECKIN

    def checkin_aberto(self, agora=None):
        """O check-in vale de 30 min antes do início até o fim: [início − 30 min, fim)."""
        agora = agora or timezone.now()
        return self.inicio - JANELA_CHECKIN <= agora < self.fim

    def em_andamento(self, agora=None):
        agora = agora or timezone.now()
        return self.inicio <= agora < self.fim

    def encerrada(self, agora=None):
        agora = agora or timezone.now()
        return agora >= self.fim

    def realizada(self, agora=None):
        """Encerrada e com pelo menos um check-in."""
        return self.encerrada(agora) and self.inscricoes.filter(checkin_em__isnull=False).exists()


class Inscricao(models.Model):
    """A participação de uma pessoa numa mesa.

    Quem sai e entra de novo reaproveita a mesma inscrição (a combinação
    mesa + usuário é única) e vai para o fim da fila (`entrou_em` é renovado).
    O check-in não é um status: é o `checkin_em` preenchido.
    """

    class Status(models.TextChoices):
        CONFIRMADO = 'confirmado', 'Confirmado'
        ESPERA = 'espera', 'Lista de espera'
        CANCELADO = 'cancelado', 'Cancelado'

    class Origem(models.TextChoices):
        AGENDA = 'agenda', 'Achou no site'
        LINK = 'link', 'Veio por um link'

    mesa = models.ForeignKey(Mesa, on_delete=models.CASCADE, related_name='inscricoes')
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='inscricoes'
    )
    status = models.CharField(max_length=10, choices=Status)
    entrou_em = models.DateTimeField(
        default=timezone.now,
        help_text='Ordem na lista de espera. Renovado quando a pessoa sai e entra de novo.',
    )
    checkin_em = models.DateTimeField('check-in em', null=True, blank=True)
    origem = models.CharField(
        max_length=10, choices=Origem, blank=True,
        help_text='O último caminho até a mesa antes de entrar. Vazio: não deu para saber.',
    )

    class Meta:
        verbose_name = 'inscrição'
        verbose_name_plural = 'inscrições'
        ordering = ['entrou_em']
        indexes = [models.Index(fields=['mesa', 'status', 'entrou_em'])]
        constraints = [
            models.UniqueConstraint(
                fields=['mesa', 'usuario'],
                name='inscricao_unica_por_mesa',
                violation_error_message='Esta pessoa já tem inscrição nesta mesa.',
            ),
            models.CheckConstraint(
                condition=Q(checkin_em__isnull=True) | Q(status='confirmado'),
                name='inscricao_checkin_so_confirmado',
                violation_error_message='Só uma inscrição confirmada pode ter check-in.',
            ),
        ]

    def __str__(self):
        return f'{self.usuario} em {self.mesa} ({self.get_status_display()})'


class AvisoDeCancelamento(models.Model):
    """A equipe abriu o WhatsApp para contar a esta pessoa que a mesa foi cancelada.

    Fica à parte da inscrição porque quem organiza também é avisado, e não tem uma.
    """

    mesa = models.ForeignKey(Mesa, on_delete=models.CASCADE, related_name='avisos')
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='avisos', verbose_name='usuário')
    avisado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'aviso de cancelamento'
        verbose_name_plural = 'avisos de cancelamento'
        constraints = [models.UniqueConstraint(fields=['mesa', 'usuario'], name='aviso_um_por_pessoa')]

    def __str__(self):
        return f'{self.usuario} · {self.mesa}'


class EventoLoja(models.Model):
    """Evento organizado pela loja (torneio, lançamento...).

    É assim que a loja diminui os lugares num horário específico: o evento
    tira `lugares` da loja enquanto acontece. Eventos grandes são cadastrados
    antes das mesas existirem, e por isso têm prioridade na prática.
    """

    loja = models.ForeignKey(Loja, on_delete=models.CASCADE, related_name='eventos')
    titulo = models.CharField('título', max_length=100)
    descricao = models.TextField('descrição', blank=True)
    inicio = models.DateTimeField('início')
    fim = models.DateTimeField()
    lugares = models.PositiveSmallIntegerField(
        default=0,
        help_text=(
            'Quantos lugares o evento tira da loja nesse horário. '
            '0 = só aparece na agenda; igual ao total da loja = fecha a loja.'
        ),
    )
    serie = models.UUIDField(
        'série', null=True, blank=True, editable=False, db_index=True,
        help_text='O mesmo em todas as semanas de um evento que se repete. Cada semana é um evento à parte.',
    )

    objects = IntervaloQuerySet.as_manager()

    class Meta:
        verbose_name = 'evento da loja'
        verbose_name_plural = 'eventos da loja'
        ordering = ['inicio']
        constraints = [
            models.CheckConstraint(
                condition=Q(fim__gt=F('inicio')),
                name='evento_fim_depois_do_inicio',
                violation_error_message='O fim do evento precisa ser depois do início.',
            ),
        ]

    def __str__(self):
        return self.titulo

    def clean(self):
        # O Django chama clean() mesmo se um campo já falhou; `lugares` pode ser None.
        if self.loja_id and self.lugares is not None and self.lugares > self.loja.lugares:
            raise ValidationError({
                'lugares': f'A loja tem só {self.loja.lugares} lugares.',
            })
