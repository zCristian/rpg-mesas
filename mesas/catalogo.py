"""Os exemplos do catálogo de componentes (/componentes/, só a equipe do site vê).

Tudo aqui é de mentira e fica só na memória: modelos que nunca são salvos e as
dataclasses que o services.py e o painel.py entregam às páginas, preenchidas à
mão. O catálogo não lê nem grava nada no banco (tests/test_catalogo.py confere).
Usar as dataclasses de verdade tem um motivo: se um campo mudar de nome, o
catálogo quebra no teste, junto com a página que usa o componente.
"""

from datetime import timedelta
from decimal import Decimal

from django import forms
from django.contrib.auth import get_user_model
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone

from .formatos import data_completa
from .horarios import Aviso, DiaDaLoja
from .models import EventoLoja, Inscricao, Jogo, Loja, Mesa
from .painel import Celula, Destaque, LinhaDoMapa, MapaDeCalor, SemanaDaEvolucao, TipoDoPainel, Variacao
from .services import DiaDaEquipe, EstadoDaMesa, Faixa, MesaDoDia, MinhaMesa, Situacao


class FormularioDeExemplo(forms.Form):
    """Um campo de cada tipo, para o <c-campo>. As vagas vêm com erro."""

    titulo = forms.CharField(label='Título', help_text='Aparece no cartão da agenda.')
    jogo = forms.ChoiceField(label='Jogo', choices=[('', 'Escolha o jogo')], required=False)
    dia = forms.ChoiceField(label='Dia')  # os dias vêm do __init__: de hoje a 30 dias
    nivel = forms.ChoiceField(label='Para quem', choices=Mesa.Nivel.choices, initial='todos', widget=forms.RadioSelect)
    duracao = forms.IntegerField(label='Horas', min_value=1, initial=4)
    vagas = forms.IntegerField(label='Vagas', min_value=1)
    regras = forms.BooleanField(label='Li as regras da loja', required=False)

    def __init__(self, *args, hoje, **kwargs):
        super().__init__(*args, **kwargs)
        dias = [hoje + timedelta(days=n) for n in range(31)]
        self.fields['dia'].choices = [(dia.isoformat(), data_completa(dia)) for dia in dias]


def _sem_link(objeto):
    """O link de um exemplo não leva a lugar nenhum: o objeto não existe no banco."""
    objeto.get_absolute_url = lambda: '#'
    return objeto


def _pessoa(nome, sobrenome, foto=''):
    pessoa = get_user_model()(username=nome.lower(), first_name=nome, last_name=sobrenome)
    pessoa.foto = foto  # a foto de verdade vem da conta Google, que um exemplo não tem
    return pessoa


def exemplos(filtro=None, agora=None):
    """O contexto da página do catálogo. `filtro` é o ?filtro= do exemplo de <c-filtros>."""
    agora = timezone.localtime(agora)
    noite = (agora + timedelta(days=2)).replace(hour=19, minute=0, second=0, microsecond=0)
    passada = noite - timedelta(days=7)

    bruno = _pessoa('Bruno', 'Almeida')
    camila = _pessoa('Camila', 'Rocha')
    diego = _pessoa('Diego', 'Martins')

    por_hora = _sem_link(Loja(nome='Loja Exemplo', cidade='São Paulo', modelo_cobranca=Loja.ModeloCobranca.HORA_MESA,
                              preco_hora=Decimal('20'), demonstracao=True))
    por_hora.proxima = noite  # o que services.lojas_com_a_proxima_mesa anota
    com_entrada = Loja(nome='Loja Entrada', modelo_cobranca=Loja.ModeloCobranca.ENTRADA, preco_entrada=Decimal('15'))
    so_consumo = Loja(nome='Loja Consumo', modelo_cobranca=Loja.ModeloCobranca.CONSUMO)

    tormenta = Jogo(nome='Tormenta20', tipo=Jogo.Tipo.RPG)
    catan = Jogo(nome='Catan', tipo=Jogo.Tipo.TABULEIRO)

    def mesa(titulo, jogo, organizador, loja, inicio, nivel=Mesa.Nivel.TODOS, status=Mesa.Status.ABERTA, confirmados=2):
        m = _sem_link(Mesa(titulo=titulo, jogo=jogo, organizador=organizador, loja=loja, inicio=inicio,
                           fim=inicio + timedelta(hours=4), vagas=4, nivel=nivel, status=status))
        m.n_confirmados = confirmados  # a contagem que a agenda anota (sem ela, a mesa iria ao banco)
        return m

    one_shot = mesa('Tormenta20: one-shot', tormenta, bruno, por_hora, noite, Mesa.Nivel.INICIANTE)
    catan_entrada = mesa('Catan com regras explicadas', catan, camila, com_entrada, noite, confirmados=4)
    catan_consumo = mesa('Catan para quem já joga', catan, diego, so_consumo, noite, Mesa.Nivel.EXPERIENTE)
    grande = mesa('Torneio de Catan', catan, camila, com_entrada, noite)
    grande.vagas = 12

    def inscricao(numero, pessoa, chegou=None):
        return Inscricao(pk=numero, usuario=pessoa, checkin_em=chegou)

    horas = [10, 14, 12, 18, 16, 20, 22, 19]
    pessoas = [8, 11, 9, 14, 12, 15, 18, 16]
    semanas = [
        SemanaDaEvolucao(
            inicio=(agora - timedelta(weeks=7 - i, days=6)).date(), fim=(agora - timedelta(weeks=7 - i)).date(),
            horas=timedelta(hours=h), pessoas=p,
            altura_horas=round(100 * h / max(horas)), altura_pessoas=round(100 * p / max(pessoas)),
            maior_em_horas=h == max(horas),
        )
        for i, (h, p) in enumerate(zip(horas, pessoas))
    ]

    def linha(dia, *contagem):
        return LinhaDoMapa(dia, [Celula(n, 0 if not n else min(4, 1 + n // 6)) for n in contagem])

    formulario = FormularioDeExemplo(hoje=agora.date(), data={
        'titulo': 'Tormenta20: one-shot', 'dia': noite.date().isoformat(), 'nivel': 'iniciante', 'duracao': '4', 'vagas': '0'})
    formulario.is_valid()  # o erro das vagas aparece embaixo do campo

    url = reverse('mesas:componentes')
    return {
        'url_do_catalogo': url,
        'pessoas': {'bruno': bruno, 'com_foto': _pessoa('Camila', 'Rocha', foto=static('img/icone-192.png')),
                    # Uma foto toda branca: sem o anel, ela some no topo do site.
                    'foto_branca': _pessoa('Diego', 'Lima', foto="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1 1'%3E%3Cpath fill='white' d='M0 0h1v1H0z'/%3E%3C/svg%3E")},
        'formulario': formulario,
        'filtros': [
            {'rotulo': rotulo, 'url': f'{url}?filtro={valor}#c-filtros' if valor else f'{url}#c-filtros',
             'ativo': valor == (filtro if filtro in ('rpg', 'tabuleiro') else '')}
            for valor, rotulo in [('', 'Tudo'), ('rpg', 'RPG'), ('tabuleiro', 'Tabuleiro')]
        ],
        'estados': [
            EstadoDaMesa(Situacao.VAGAS, vagas=3, espera=0),
            EstadoDaMesa(Situacao.VAGAS, vagas=1, espera=0),
            EstadoDaMesa(Situacao.LOTADA, vagas=0, espera=4),
            EstadoDaMesa(Situacao.LOJA_CHEIA, vagas=0, espera=0),
            EstadoDaMesa(Situacao.ANDAMENTO, vagas=0, espera=0),
            EstadoDaMesa(Situacao.ENCERRADA, vagas=0, espera=0),
            EstadoDaMesa(Situacao.CANCELADA, vagas=0, espera=0),
        ],
        'loja': por_hora,
        'hoje': timezone.localdate(),
        'jogos': {'tormenta': tormenta, 'catan': catan},
        'agenda': [
            {'mesa': one_shot, 'estado': EstadoDaMesa(Situacao.VAGAS, vagas=2, espera=0), 'custo': one_shot.custo_por_pessoa(entrando=True)},
            {'mesa': catan_entrada, 'estado': EstadoDaMesa(Situacao.LOTADA, vagas=0, espera=3)},
            {'mesa': catan_consumo, 'estado': EstadoDaMesa(Situacao.LOJA_CHEIA, vagas=0, espera=0)},
        ],
        'evento': EventoLoja(titulo='Torneio de Magic', descricao='Inscrições no balcão.',
                             inicio=noite - timedelta(hours=5), fim=noite - timedelta(hours=1)),
        'minhas_proximas': [
            MinhaMesa(one_shot, 'organizador'),
            MinhaMesa(catan_entrada, 'confirmado'),
            MinhaMesa(catan_consumo, 'espera', posicao=2),
            MinhaMesa(one_shot, 'confirmado', checkin_em=noite),
        ],
        'destaques': [
            Destaque('11', 'pessoas ficaram de fora das mesas de Catan.', 'Vale outro exemplar ou mais mesas.', 'atencao'),
            Destaque('19h', 'de quinta: o horário mais cheio.'),
            Destaque('4', 'pessoas jogaram Catan 3 vezes ou mais.', 'Público para expansões.', 'bom'),
        ],
        'variacoes': [Variacao(31), Variacao(-12), Variacao(0)],
        'receita': Decimal('1240'),
        'tipos': [
            TipoDoPainel('rpg', 'RPG', mesas=12, pessoas=40, horas=timedelta(hours=48), parte=62),
            TipoDoPainel('tabuleiro', 'Tabuleiro', mesas=9, pessoas=35, horas=timedelta(hours=29), parte=38),
        ],
        'semanas': semanas,
        'mapa': MapaDeCalor(
            horarios=['14h', '16h', '19h'],
            linhas=[linha('Seg', 0, 0, 4), linha('Ter', 0, 0, 0), linha('Qua', 0, 3, 9), linha('Qui', 0, 0, 22),
                    linha('Sex', 0, 6, 14), linha('Sáb', 12, 17, 8), linha('Dom', 7, 5, 0)],
            semanas=4,
        ),
        # A página da mesa: com vagas (para quem não entrou), depois de entrar, loja cheia, e acima de 10 lugares.
        'assentos': [
            {'mesa': one_shot, 'estado': EstadoDaMesa(Situacao.VAGAS, vagas=2, espera=0), 'jogadores': [camila, diego], 'link': url},
            {'mesa': one_shot, 'estado': EstadoDaMesa(Situacao.VAGAS, vagas=1, espera=0), 'jogadores': [camila, diego], 'voce': diego},
            {'mesa': grande, 'estado': EstadoDaMesa(Situacao.VAGAS, vagas=10, espera=0), 'jogadores': [camila, diego], 'voce': diego},
        ],
        # A tela do QR: dois já chegaram, e acima de 10 pessoas.
        'chegadas': [
            [inscricao(1, camila, chegou=noite - timedelta(minutes=12)), inscricao(2, diego, chegou=noite - timedelta(minutes=5)),
             inscricao(3, _pessoa('Elisa', 'Moraes')), inscricao(4, _pessoa('Felipe', 'Barros'))],
            [inscricao(numero, pessoa, chegou=noite if numero < 6 else None)
             for numero, pessoa in enumerate([camila, diego, bruno] * 4, start=1)],
        ],
        # A área da loja: um dia comum, um com horário especial e um fechado.
        'avisos_da_loja': [Aviso('Loja fechada', 'Falta de luz'), Aviso('Aberta das 10h às 23h')],
        'dias_da_loja': [
            DiaDaEquipe(DiaDaLoja(noite.date(), ((noite.replace(hour=14), noite.replace(hour=22)),)),
                        mesas=(MesaDoDia(one_shot, 4, True),) * 3, eventos=(), aberto=(Faixa('31', '61'),),
                        ocupado=(Faixa('31', '23'), Faixa('62', '23', '0', '50'), Faixa('69', '23', '50', '50'))),
            DiaDaEquipe(DiaDaLoja(noite.date(), ((noite.replace(hour=10), noite.replace(hour=23)),), (Aviso('Aberta'),)),
                        mesas=(), eventos=(EventoLoja(),), aberto=(Faixa('0', '100'),),
                        ocupado=(Faixa('0', '31', evento=True),)),
            DiaDaEquipe(DiaDaLoja(noite.date(), (), (Aviso('Loja fechada', 'Manutenção'),)), (), (), (), ()),
        ],
        'mesas_marcaveis': [MesaDoDia(one_shot, 4, True), MesaDoDia(catan_entrada, 3, False), MesaDoDia(catan_consumo, 1, True)],
        'mesa': one_shot,
        'outra_mesa': catan_entrada,
    }
