"""A borda evolui com as mesas: linha na 1ª, moldura na 4ª, adereço na 10ª (vault, nota 11).

Conta a mesa que já acabou e que a pessoa jogou, com check-in, ou organizou, se
alguém fez check-in: a mesma "mesa realizada" do painel da loja. É calculado na
hora, sem contador guardado, então as mesas antigas valem.
"""

from collections import Counter

from django.db.models import Count, Exists, OuterRef
from django.utils import timezone

from mesas.models import Inscricao, Mesa

SEM_BORDA, LINHA, MOLDURA, ADERECO = range(4)
CHEGA_NA = {LINHA: 1, MOLDURA: 4, ADERECO: 10}  # etapa → a mesa em que ela chega


def etapa_com(mesas):
    """3 mesas → LINHA; 4 → MOLDURA; 9 → MOLDURA; 10 → ADERECO."""
    return max((etapa for etapa, minimo in CHEGA_NA.items() if mesas >= minimo), default=SEM_BORDA)


def o_que_falta(mesas):
    """A frase do perfil, ou '' para quem já tem tudo."""
    if not mesas:
        return 'A primeira borda chega com a primeira mesa.'
    proxima = etapa_com(mesas) + 1
    if proxima not in CHEGA_NA:
        return ''
    faltam = CHEGA_NA[proxima] - mesas
    quantas = 'Falta 1 mesa' if faltam == 1 else f'Faltam {faltam} mesas'
    return f'{quantas} para {"a moldura" if proxima == MOLDURA else "o adereço"}.'


def mesas_de(ids, agora=None):
    """Quantas mesas cada pessoa jogou ou organizou, em 2 consultas: Counter({pk: 4})."""
    acabaram = Mesa.objects.filter(status=Mesa.Status.ABERTA, fim__lte=agora or timezone.now())
    jogou = (Inscricao.objects.filter(usuario__in=ids, checkin_em__isnull=False, mesa__in=acabaram)
             .values('usuario').annotate(n=Count('pk')).values_list('usuario', 'n').order_by())
    organizou = (acabaram.filter(Exists(Inscricao.objects.filter(mesa=OuterRef('pk'), checkin_em__isnull=False)),
                                 organizador__in=ids)
                 .values('organizador').annotate(n=Count('pk')).values_list('organizador', 'n').order_by())
    return Counter(dict(jogou)) + Counter(dict(organizou))
