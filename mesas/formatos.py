"""Como horas, datas, durações e valores aparecem no site (pt-BR).

Funções simples, sem banco. As páginas usam pelos filtros de
`templatetags/formatos.py` ({% load formatos %}), e os textos do WhatsApp e
da prévia do link (compartilhar.py) usam direto, para tudo sair igual.

Os nomes dos dias ficam aqui, e não no locale do sistema: o servidor de
produção pode não ter o pt-BR instalado.
"""

from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from django.utils import timezone

from .models import Loja

DIAS = ['Segunda', 'Terça', 'Quarta', 'Quinta', 'Sexta', 'Sábado', 'Domingo']
DIAS_CURTOS = ['Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom']

# Espaço que não quebra linha: "R$" e o número nunca ficam em linhas separadas.
ESPACO_FIXO = '\u00a0'


def _data(valor):
    """date ou datetime (convertido para a hora local) → date."""
    if isinstance(valor, datetime):
        return timezone.localtime(valor).date()
    return valor


def hora(momento):
    """19:00 → "19h"; 19:30 → "19h30"."""
    local = timezone.localtime(momento)
    return f'{local.hour}h{local.minute:02d}' if local.minute else f'{local.hour}h'


def hora_do_relogio(valor):
    """time(19, 0) → "19h"; time(19, 30) → "19h30"."""
    return f'{valor.hour}h{valor.minute:02d}' if valor.minute else f'{valor.hour}h'


def horario(inicio, fim):
    """"19h–23h" (com travessão curto, como em agenda impressa)."""
    return f'{hora(inicio)}–{hora(fim)}'


def duracao(tempo):
    """timedelta → "4h", "3h30", "45min" ("0h" sem nada: um período sem mesas no painel)."""
    horas, minutos = divmod(int(tempo.total_seconds() // 60), 60)
    if not horas and not minutos:
        return '0h'
    if not horas:
        return f'{minutos}min'
    return f'{horas}h{minutos:02d}' if minutos else f'{horas}h'


def dia_e_data(valor):
    """"Quinta, 24/12"."""
    data = _data(valor)
    return f'{DIAS[data.weekday()]}, {data:%d/%m}'


def no_dia(data, com_data=False):
    """"no domingo", "na sexta"; com a data, "na sexta, 15/01"."""
    nome = DIAS[data.weekday()].lower()
    quando = f'{"no" if data.weekday() >= 5 else "na"} {nome}'
    return f'{quando}, {data:%d/%m}' if com_data else quando


def dia_e_mes(valor):
    """"26/11" (os rótulos das colunas da evolução, no painel)."""
    return f'{_data(valor):%d/%m}'


def data_completa(valor):
    """"Quinta, 24/12/2026" (dia, mês e ano, em qualquer navegador)."""
    data = _data(valor)
    return f'{DIAS[data.weekday()]}, {data:%d/%m/%Y}'


def data_passada(valor):
    """"20/12" neste ano; "20/12/2025" nos outros."""
    data = _data(valor)
    return f'{data:%d/%m}' if data.year == timezone.localdate().year else f'{data:%d/%m/%Y}'


def nome_do_dia(valor):
    """"Quinta"."""
    return DIAS[_data(valor).weekday()]


def dia_curto(valor):
    """"Qui 24/12" (para a prévia do link, onde o espaço é pouco)."""
    data = _data(valor)
    return f'{DIAS_CURTOS[data.weekday()]} {data:%d/%m}'


def rotulo_do_dia(valor, hoje):
    """Título de um dia da agenda: "Hoje", "Amanhã" ou "Quinta, 24/12"."""
    data = _data(valor)
    if data == hoje:
        return 'Hoje'
    if (data - hoje).days == 1:
        return 'Amanhã'
    return dia_e_data(data)


def numero_em_reais(valor):
    """O número, sem o "R$": 16 → "16"; 26.666 → "26,67"; 1234.5 → "1.234,50".

    Valor redondo sem centavos, quebrado com centavos (decisão de 2026-12-22).
    O preço do cartão da agenda usa sozinho, com o "R$" menor ao lado.
    """
    valor = Decimal(valor).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    if valor == valor.to_integral_value():
        return f'{int(valor):,}'.replace(',', '.')
    # Formato americano (1,234.50) com os separadores trocados.
    return f'{valor:,.2f}'.translate(str.maketrans(',.', '.,'))


def reais(valor):
    """16 → "R$ 16"; 26.666 → "R$ 26,67"; 1234.5 → "R$ 1.234,50"."""
    return f'R${ESPACO_FIXO}{numero_em_reais(valor)}'


def vagas(n):
    return '1 vaga' if n == 1 else f'{n} vagas'


def custo_resumido(mesa):
    """O custo em uma linha, para quem recebe o link: conforme a cobrança da loja.

    hora de mesa → "R$ 15 por pessoa" (o que a pessoa paga se entrar: ver Mesa.custo_por_pessoa)
    entrada      → "Entrada R$ 15 por pessoa"
    consumo      → "Só consumo no local"
    """
    modelo = mesa.loja.modelo_cobranca
    if modelo == Loja.ModeloCobranca.HORA_MESA:
        return f'{reais(mesa.custo_por_pessoa(entrando=True))} por pessoa'
    if modelo == Loja.ModeloCobranca.ENTRADA:
        return f'Entrada {reais(mesa.loja.preco_entrada)} por pessoa'
    return 'Só consumo no local'


def cobranca_da_loja(loja):
    """Como a loja cobra, para o topo da agenda (decisão de 2026-12-22)."""
    modelo = loja.modelo_cobranca
    if modelo == Loja.ModeloCobranca.HORA_MESA:
        return f'Mesa a {reais(loja.preco_hora)}/h, dividido entre quem joga'
    if modelo == Loja.ModeloCobranca.ENTRADA:
        return f'Entrada {reais(loja.preco_entrada)} por pessoa (vale o dia todo) + consumo'
    return 'Sem taxa de mesa: só o consumo no local'
