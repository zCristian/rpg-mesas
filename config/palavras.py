"""Palavras impróprias nos textos que todo mundo vê: o título e a descrição da
mesa e o nome da pessoa (decisão de 2026-12-24).

Só palavras inteiras, para "A disputa pelo trono" passar. Antes de comparar,
desfaz os disfarces comuns: maiúscula e acento, número ou símbolo no lugar de
letra ("m3rda"), letra repetida ("merdaaa") e letras separadas ("m e r d a").

Ficam de fora da lista, de propósito:
- o vocabulário de RPG e de terror (matar, sangue, demônio, nazista);
- palavras com um uso comum: rola (o nome do site), pau, pinto (sobrenome),
  pica (pica-pau), veado, corno;
- sexo, que aparece em avisos de conteúdo ("sem cenas de sexo").
Estupro entra na lista: a palavra sozinha já é gatilho para muita gente. O aviso
de conteúdo pode dizer "violência sexual".
Nenhuma lista pega tudo: o que escapar, a equipe da loja cancela.
"""

import re
import unicodedata

from django.core.exceptions import ValidationError

MENSAGEM = 'Palavras impróprias são proibidas.'

# No singular e sem acento: o plural com "s" é conferido também.
_LISTA = """
    arrombada arrombado babaca bicha bixa boceta boquete bosta buceta bunda caceta cacete cagada cagado
    cagar caralho cu cuzao cuzinho estuprada estuprado estuprador estupradora estupradores estuprar estupro escrota escroto fdp fode foda fodao fodase foder fodida
    fodido hentai krl merda mongoloide pentelho penis piroca pornografia porno porra pqp punheta punheteiro
    puta putaria puteiro putinha puto retardada retardado siririca suruba tesao tnc traveco
    vadia vagabunda vagina viadinho viado vsf vtnc xereca xota xoxota
    asshole bitch cunt faggot fuck fucker fucking nigga nigger porn pussy shit slut whore
"""

# Parecem com uma da lista, mas são outra coisa.
_PERMITIDAS = {'porras'}  # sobrenome

_DISFARCES = str.maketrans('013457@$!', 'oieastasi')


def _sem_repetir(palavra):
    """"merdaaa" → "merda". A lista passa pela mesma conta: "porra" → "pora"."""
    return re.sub(r'(.)\1+', r'\1', palavra)


PROIBIDAS = frozenset(_sem_repetir(palavra) for palavra in _LISTA.split())


def _palavras(texto):
    """As palavras do texto, sem os disfarces, e as letras soltas em sequência juntas."""
    sem_acento = ''.join(
        letra for letra in unicodedata.normalize('NFKD', texto.casefold()) if not unicodedata.combining(letra)
    )
    sem_acento = re.sub(r'\bcu chulain\w*', ' ', sem_acento)  # o herói irlandês
    # O "!" no meio pode ser um "i"; no fim, é só pontuação.
    palavras = [palavra.rstrip('!') for palavra in re.findall(r'[a-z0-9@$!]+', sem_acento)]
    yield from palavras
    soltas = ''.join(palavra if len(palavra) == 1 else ' ' for palavra in palavras)
    yield from (juntas for juntas in soltas.split() if len(juntas) >= 3)


def tem_palavra_impropria(texto):
    for palavra in _palavras(texto):
        if palavra in _PERMITIDAS or palavra.isdigit():
            continue
        limpa = _sem_repetir(palavra.translate(_DISFARCES))
        if limpa in PROIBIDAS or limpa.removesuffix('s') in PROIBIDAS:
            return True
    return False


def sem_palavra_impropria(texto):
    """Validador para os campos de formulário."""
    if tem_palavra_impropria(texto):
        raise ValidationError(MENSAGEM, code='palavra_impropria')
