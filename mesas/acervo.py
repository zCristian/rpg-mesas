"""O acervo da loja: procurar um jogo, as cópias em uso e o que a equipe muda (2026-12-25).

Regras decididas com o usuário:
- Dá para criar mesa com um jogo que a loja não tem: "Eu levo o jogo".
- A mesma cópia em duas mesas no mesmo horário só avisa. Quem está na loja pode
  trocar de jogo a qualquer momento.
- Só os jogos de jogar na loja; os que estão à venda ficam fora.
"""

import re
import unicodedata
from dataclasses import dataclass
from datetime import timedelta

from django.db import transaction
from django.db.models import Count
from django.utils import timezone
from django.utils.text import slugify

from .formatos import dia_e_mes, duracao, no_dia
from .models import Jogo, JogoDaLoja, Mesa

NOME_MAXIMO = Jogo._meta.get_field('nome').max_length
LINHAS_MAXIMO = 500
SEM_LIMITE = 99  # pessoas
NA_FRENTE = 3  # os mais jogados que abrem a lista
RECENTE = timedelta(weeks=4)  # os "mais jogados" olham as últimas 4 semanas


def chave(nome):
    """Para comparar nomes escritos de jeitos diferentes: "Café  Express!" → "cafe express"."""
    sem_acento = unicodedata.normalize('NFKD', nome).encode('ascii', 'ignore').decode()
    return ' '.join(re.findall(r'[a-z0-9]+', sem_acento.lower())) or nome.strip().casefold()


# --- Procurar ---

@dataclass(frozen=True)
class NaLista:
    item: JogoDaLoja
    ficha: str   # "3 a 4 pessoas · 1h30"
    mesa: str    # "Mesa na quarta", ou "" sem mesa marcada
    vezes: int = 0  # mesas que aconteceram nas últimas 4 semanas


def ficha(item):
    partes = []
    if pessoas := pessoas_do_jogo(item):
        partes.append(f'{pessoas} pessoa' if pessoas == '1' else f'{pessoas} pessoas')
    if item.minutos:
        partes.append(duracao(timedelta(minutes=item.minutos)))
    return ' · '.join(partes)


def pessoas_do_jogo(item):
    """"3 a 4", "2", "2 ou mais" (a caixa diz até 99) ou "" (não preenchido)."""
    de, ate = item.pessoas_de or item.pessoas_ate, item.pessoas_ate or item.pessoas_de
    if not de:
        return ''
    if ate >= SEM_LIMITE:
        return f'{de} ou mais'
    return str(de) if de == ate else f'{de} a {ate}'


def na_estante(loja):
    """Os jogos que dá para pegar agora."""
    return list(loja.acervo.filter(na_estante=True).select_related('jogo'))


def filtrar(itens, busca='', pessoas=None, minutos=None, facil=False, tag=''):
    """Os itens que servem. Um jogo sem a informação pedida fica de fora: não dá para prometer que ele serve."""
    termo = chave(busca) if busca.strip() else ''

    def serve(item):
        if termo and termo not in chave(item.jogo.nome):
            return False
        if pessoas:
            de, ate = item.pessoas_de or item.pessoas_ate, item.pessoas_ate or item.pessoas_de
            if not de or not de <= pessoas <= ate:
                return False
        if minutos and not (item.minutos and item.minutos <= minutos):
            return False
        if tag and tag not in item.jogo.tags:
            return False
        return item.facil or not facil

    return [item for item in itens if serve(item)]


def procurar(loja, itens=None, agora=None, **filtros):
    """Os jogos que servem: os mais jogados na frente (até 3) e o resto em ordem alfabética, com a próxima mesa de cada um."""
    itens = filtrar(na_estante(loja) if itens is None else itens, **filtros)
    itens.sort(key=lambda item: chave(item.jogo.nome))
    agora = agora or timezone.now()
    proximas, vezes = (_proximas_mesas(loja, agora), vezes_jogado(loja, agora)) if itens else ({}, {})
    jogos = [NaLista(item, ficha(item), proximas.get(item.jogo_id, ''), vezes.get(item.jogo_id, 0)) for item in itens]
    na_frente = mais_jogados(jogos)
    return na_frente + [jogo for jogo in jogos if jogo not in na_frente]


def vezes_jogado(loja, agora=None):
    """{jogo: mesas que aconteceram nas últimas 4 semanas}. Aconteceu: já acabou e teve check-in, como no painel."""
    agora = agora or timezone.now()
    return dict(Mesa.objects.filter(
        loja=loja, status=Mesa.Status.ABERTA, inicio__gte=agora - RECENTE, fim__lte=agora, inscricoes__checkin_em__isnull=False,
    ).order_by().values('jogo').annotate(vezes=Count('pk', distinct=True)).values_list('jogo', 'vezes'))


def mais_jogados(jogos, quantos=NA_FRENTE):
    """Destes jogos, os que tiveram mais mesas; no empate, a ordem alfabética."""
    return sorted((jogo for jogo in jogos if jogo.vezes), key=lambda jogo: -jogo.vezes)[:quantos]


def mesas_do_jogo(loja, jogo, agora=None):
    """As mesas marcadas que ainda não começaram, a mais próxima primeiro."""
    return (Mesa.objects.filter(loja=loja, jogo=jogo, status=Mesa.Status.ABERTA, inicio__gt=agora or timezone.now())
            .select_related('jogo', 'loja').com_contagens().order_by('inicio'))


def _proximas_mesas(loja, agora):
    """{jogo: "Mesa hoje" | "Mesa na quarta" | "Mesa em 14/01"}: o nome do dia só vale até 6 dias à frente."""
    hoje, proximas = timezone.localdate(agora), {}
    mesas = Mesa.objects.filter(loja=loja, status=Mesa.Status.ABERTA, inicio__gt=agora).order_by('inicio')
    for jogo, inicio in mesas.values_list('jogo', 'inicio'):
        data = timezone.localdate(inicio)
        dias = (data - hoje).days
        quando = 'hoje' if dias == 0 else 'amanhã' if dias == 1 else no_dia(data) if dias < 7 else f'em {dia_e_mes(data)}'
        proximas.setdefault(jogo, f'Mesa {quando}')
    return proximas


# --- Criar mesa ---

def jogo_do_catalogo(nome):
    """O Jogo com esse nome, sem ligar para acento, maiúscula ou pontuação; None se não existe."""
    procurado = chave(nome)
    return next((jogo for jogo in Jogo.objects.order_by('sugerido', 'pk') if chave(jogo.nome) == procurado), None)


def guardar_jogo(jogo):
    """Grava um Jogo novo, com um endereço (slug) que ninguém usa. Se já existe com esse nome, devolve o que existe."""
    if existente := jogo_do_catalogo(jogo.nome):
        return existente
    base = slugify(jogo.nome)[:44] or 'jogo'
    usados = set(Jogo.objects.filter(slug__startswith=base).values_list('slug', flat=True))
    jogo.slug = next(s for s in (base, *(f'{base}-{n}' for n in range(2, 1000))) if s not in usados)
    jogo.save()
    return jogo


def aviso_de_copias(loja, jogo, inicio, fim):
    """Se todas as cópias já estão em outras mesas no horário, a frase que avisa; senão, ""."""
    item = loja.acervo.filter(jogo=jogo).first() if jogo.pk else None
    if not item:
        return ''
    outras = list(Mesa.objects.filter(loja=loja, jogo=jogo, leva_o_jogo=False, status=Mesa.Status.ABERTA,
                                      inicio__lt=fim, fim__gt=inicio).values_list('inicio', 'fim'))
    # O pico de uso acontece sempre no começo de alguma mesa (ou desta).
    momentos = [inicio, *(i for i, _ in outras if i > inicio)]
    if max(sum(i <= momento < f for i, f in outras) for momento in momentos) < item.copias:
        return ''
    if item.copias == 1:
        return f'A única cópia de {jogo.nome} já está em outra mesa nesse horário.'
    return f'As {item.copias} cópias de {jogo.nome} já estão em outras mesas nesse horário.'


# --- A equipe cuida ---

@dataclass(frozen=True)
class LinhaColada:
    nome: str
    copias: int | None  # None: a linha não disse
    item: JogoDaLoja | None  # o que já está no acervo


def ler_lista(loja, texto):
    """Um jogo por linha, com as cópias no fim se houver mais de uma: "Catan 2".

    Só 1 ou 2 algarismos depois de um espaço contam como cópias: "Bristol 1350"
    e "7 Wonders" são nomes. O nome repetido fica uma vez só, com a última linha.
    """
    no_acervo = {chave(item.jogo.nome): item for item in loja.acervo.select_related('jogo')}
    linhas = {}
    for linha in texto.splitlines()[:LINHAS_MAXIMO]:
        linha = ' '.join(linha.split())
        if not linha:
            continue
        copias = None
        if achado := re.fullmatch(r'(.*\D)[ ,;x]+(\d{1,2})', linha):
            nome, copias = achado[1].rstrip(' ,;'), max(int(achado[2]), 1)
        else:
            nome = linha
        nome = nome[:NOME_MAXIMO].strip()
        linhas[chave(nome)] = LinhaColada(nome, copias, no_acervo.get(chave(nome)))
    return list(linhas.values())


def completar(jogo, descricao='', tags=()):
    """Descrição e tags, só onde o jogo ainda não tem: valem para todas as lojas, e uma não muda a da outra.

    Confere no próprio UPDATE: se duas lojas salvam juntas, fica o que chegou primeiro.
    """
    if descricao:
        Jogo.objects.filter(pk=jogo.pk, descricao='').update(descricao=descricao)
    if tags:
        Jogo.objects.filter(pk=jogo.pk, tags=[]).update(tags=list(tags))


@transaction.atomic
def por_no_acervo(loja, nome, copias=None, descricao='', tags=(), **ficha_do_jogo):
    """Põe um jogo no acervo ou atualiza o que já está lá. Só muda o que veio preenchido."""
    jogo = guardar_jogo(Jogo(nome=nome, tipo=Jogo.Tipo.TABULEIRO))
    if jogo.sugerido:
        jogo.sugerido = False  # a loja tem o jogo: passa a valer como sugestão para todos
        jogo.save(update_fields=['sugerido'])
    completar(jogo, descricao, tags)
    item = JogoDaLoja.objects.filter(loja=loja, jogo=jogo).first() or JogoDaLoja(loja=loja, jogo=jogo)
    if copias:
        item.copias = copias
    for campo, valor in ficha_do_jogo.items():
        if valor:
            setattr(item, campo, valor)
    item.full_clean()
    item.save()
    return item
