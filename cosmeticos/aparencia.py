"""Como a peça (o hexágono) de cada pessoa aparece.

As views chamam vestir() com as pessoas da página, e o <c-assentos.peca> lê
`pessoa.aparencia`. Quem não foi vestido sai com a peça padrão, roxa: esquecer
o vestir() tira a cor, mas não quebra a página nem consulta o banco sem querer.
"""

from dataclasses import dataclass

from django.conf import settings

from . import etapas
from .catalogo import CORES, NENHUM, SIMPLES, SO_A_LINHA, TITULOS, Adereco, Moldura, Titulo
from .models import Escolha

LINHA_SEM_TITULO = '#ffffffd9'

# O anel de quem não tem título: a lateral da peça vira o anel, e um tom mais escuro, a lateral.
MOLDURA_SIMPLES = Moldura(anel='var(--assento-lado)', lado='var(--assento-fundo)')


@dataclass(frozen=True)
class Aparencia:
    cor: str = ''  # o slug no catálogo; vazio é a peça padrão
    titulo: Titulo | None = None
    mesas: int = 0
    linha: str = ''  # a cor da linha, se ela aparece
    filete: str = ''  # a mesma linha, dentro da moldura simples
    moldura: Moldura | None = None
    adereco: Adereco | None = None

    @property
    def etapa(self):
        return etapas.etapa_com(self.mesas)


PADRAO = Aparencia()


def montar(cor='', titulo='', moldura='', adereco='', mesas=0):
    """A aparência de quem escolheu isto e tem tantas mesas.

    O que saiu do catálogo volta ao padrão. A borda para na etapa da pessoa:
    a moldura escolhida só aparece na 4ª mesa, e o adereço, na 10ª.
    """
    etapa = etapas.etapa_com(mesas)
    titulo = TITULOS.get(titulo)
    cor_da_linha = titulo.linha if titulo else LINHA_SEM_TITULO

    anel = None
    if etapa >= etapas.MOLDURA and moldura != SO_A_LINHA:
        dono = None if moldura == SIMPLES else TITULOS.get(moldura, titulo)
        anel = dono.moldura if dono else MOLDURA_SIMPLES
    enfeite = None
    if etapa >= etapas.ADERECO and adereco != NENHUM:
        dono = TITULOS.get(adereco, titulo)
        enfeite = dono.adereco if dono else None

    return Aparencia(
        cor=cor if cor in CORES else '', titulo=titulo, mesas=mesas, moldura=anel, adereco=enfeite,
        linha=cor_da_linha if etapa >= etapas.LINHA and not anel else '',
        filete=cor_da_linha if anel is MOLDURA_SIMPLES else '',
    )


def vestir(pessoas, com_borda=True):
    """Põe `aparencia` em cada pessoa, com 3 consultas, seja qual for o número delas.

    Sem a borda (o topo do site, onde a peça é pequena demais para ela), é 1.
    Com a chave COSMETICOS desligada, não faz nada e não lê o banco.
    """
    pessoas = list(pessoas)
    if not settings.COSMETICOS or not pessoas:
        return
    ids = {pessoa.pk for pessoa in pessoas}
    escolhas = Escolha.objects.in_bulk(ids)
    mesas = etapas.mesas_de(ids) if com_borda else {}
    for pessoa in pessoas:
        e = escolhas.get(pessoa.pk) or Escolha()
        pessoa.peca_escolhida = e
        pessoa.aparencia = montar(e.cor, e.titulo, e.moldura, e.adereco, mesas.get(pessoa.pk, 0))


# etapa → título do aviso, texto, botão e a aba que ele abre
AVISOS = {
    etapas.LINHA: ('Sua primeira borda', f'Ela evolui na {etapas.CHEGA_NA[etapas.MOLDURA]}ª mesa.', 'Escolher o título', 'titulo'),
    etapas.MOLDURA: ('Sua borda evoluiu', 'Agora dá para escolher a moldura.', 'Escolher a moldura', 'moldura'),
    etapas.ADERECO: ('Sua borda evoluiu', 'Agora dá para escolher o adereço.', 'Escolher o adereço', 'adereco'),
}


def evolucao(pessoa):
    """O aviso da etapa a que a pessoa chegou e ainda não viu, ou None."""
    if not hasattr(pessoa, 'peca_escolhida'):
        vestir([pessoa])
    e = pessoa.peca_escolhida
    mesas = etapas.mesas_de([pessoa.pk])[pessoa.pk]
    etapa = etapas.etapa_com(mesas)
    if etapa <= e.etapa_avisada:
        return None
    titulo, texto, botao, aba = AVISOS[etapa]
    if etapa > etapas.LINHA:
        texto = f'{mesas} mesas jogadas. {texto}'
    escolhas = (e.cor, e.titulo, e.moldura, e.adereco)
    return {'titulo': titulo, 'texto': texto, 'botao': botao, 'aba': aba, 'etapa': etapa,
            'antes': montar(*escolhas, mesas=etapas.CHEGA_NA[etapa] - 1), 'agora': montar(*escolhas, mesas=mesas)}
