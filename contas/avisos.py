"""Avisos automáticos: a notificação que chega no celular ou no computador (Web Push).

Cada navegador em que a pessoa ativa os avisos vira um Aparelho: um endereço no serviço de
notificações do próprio navegador (Google, Apple, Mozilla ou Microsoft) e duas chaves. O site
cifra o texto para aquele aparelho e manda para lá; o serviço entrega, mesmo com o site
fechado, e o service worker (templates/pwa/sw.js) mostra.

Quem é avisado, e do quê, é regra das mesas: mesas/avisos.py.
"""

import base64
import binascii
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import cache
from threading import Thread
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.utils import timezone
from py_vapid import Vapid
from pywebpush import WebPushException, webpush

from .models import Aparelho

logger = logging.getLogger(__name__)

# O endereço vem do navegador da pessoa, e é o nosso servidor que o chama: só vale o dos
# serviços de verdade. Sem isso, alguém faria o servidor chamar o endereço que quisesse.
SERVICOS = ('fcm.googleapis.com', 'push.services.mozilla.com', 'push.apple.com', 'notify.windows.com')
APARELHOS_POR_PESSOA = 10
VALIDADE_MAXIMA = timedelta(days=7)
ESPERA = 10  # segundos por aparelho


@dataclass(frozen=True)
class Mensagem:
    pessoas: tuple     # pks de quem recebe
    titulo: str
    texto: str
    url: str           # a página que o toque abre, no próprio site
    ate: datetime      # aparelho desligado: depois desta hora, não entrega mais


# --- A assinatura do site ---

@cache
def _chave():
    """A chave que prova ao serviço que a notificação é nossa. Sai da SECRET_KEY: não há outra para guardar.

    Se a SECRET_KEY mudar, a chave muda junto, e o static/js/avisos.js refaz o registro na visita seguinte.
    """
    segredo = HKDF(hashes.SHA256(), 48, salt=None, info=b'vai-rolar/avisos').derive(settings.SECRET_KEY.encode())
    ordem = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551  # da curva P-256
    return ec.derive_private_key(int.from_bytes(segredo) % (ordem - 1) + 1, ec.SECP256R1())


@cache
def chave_publica():
    """A parte que vai na página: com ela, o navegador só aceita notificação deste site."""
    ponto = _chave().public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(ponto).rstrip(b'=').decode()


# --- Os aparelhos ---

def registrar(usuario, endereco, p256dh, auth):
    """Guarda o aparelho para a pessoa. Num aparelho em que outra entrou, ele passa a ser de quem entrou agora."""
    _conferir(endereco, p256dh, auth)
    aparelho, _ = Aparelho.objects.update_or_create(
        endereco=endereco, defaults={'usuario': usuario, 'p256dh': p256dh, 'auth': auth, 'visto_em': timezone.now()},
    )
    antigos = usuario.aparelhos.order_by('-visto_em', '-pk').values_list('pk', flat=True)[APARELHOS_POR_PESSOA:]
    Aparelho.objects.filter(pk__in=list(antigos)).delete()
    return aparelho


def _conferir(endereco, p256dh, auth):
    if not all(isinstance(valor, str) for valor in (endereco, p256dh, auth)) or len(endereco) > 1000:
        raise ValidationError('Registro inválido.')
    try:
        partes = urlsplit(endereco)
        servico = partes.hostname or ''
        porta = partes.port
        ponto, segredo = _decodificar(p256dh), _decodificar(auth)
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ponto)
    except (ValueError, binascii.Error) as erro:
        raise ValidationError('Registro inválido.') from erro
    conhecido = any(servico == nome or servico.endswith(f'.{nome}') for nome in SERVICOS)
    if partes.scheme != 'https' or porta not in (None, 443) or partes.username or not conhecido or len(segredo) != 16:
        raise ValidationError('Registro inválido.')


def _decodificar(texto):
    return base64.b64decode(texto + '=' * (-len(texto) % 4), altchars=b'-_', validate=True)


# --- O envio ---

def enviar(mensagens):
    """Manda as mensagens depois que a transação terminar, sem segurar a página de quem tocou no botão.

    Se a operação for desfeita, ninguém é avisado. Se o envio falhar, a operação continua valendo.
    """
    if mensagens:
        transaction.on_commit(lambda: _separar(mensagens), robust=True)


def _separar(mensagens):
    aparelhos = {}
    for aparelho in Aparelho.objects.filter(usuario__in={pk for m in mensagens for pk in m.pessoas}):
        aparelhos.setdefault(aparelho.usuario_id, []).append(aparelho)
    entregas = [(aparelho, m) for m in mensagens for pk in m.pessoas for aparelho in aparelhos.get(pk, ())]
    if entregas:
        Thread(target=_entregar_todas, args=(entregas,)).start()


def _entregar_todas(entregas):
    try:
        with ThreadPoolExecutor(max_workers=8) as fila:
            sumiram = {aparelho.pk for (aparelho, _), existe in zip(entregas, fila.map(_entregar, *zip(*entregas))) if not existe}
        if sumiram:
            Aparelho.objects.filter(pk__in=sumiram).delete()
    except Exception:
        logger.exception('Os avisos não saíram.')
    finally:
        connection.close()  # a conexão é desta thread, e ela acaba aqui


def _entregar(aparelho, mensagem):
    """Manda a um aparelho. Devolve False se ele não existe mais (a pessoa desativou ou apagou o navegador)."""
    segundos = (min(mensagem.ate, timezone.now() + VALIDADE_MAXIMA) - timezone.now()).total_seconds()
    try:
        webpush(
            {'endpoint': aparelho.endereco, 'keys': {'p256dh': aparelho.p256dh, 'auth': aparelho.auth}},
            json.dumps({'titulo': mensagem.titulo, 'texto': mensagem.texto, 'url': mensagem.url}),
            vapid_private_key=Vapid(_chave()),
            vapid_claims={'sub': settings.ENDERECO_DO_SITE},  # quem manda: o endereço do site, nunca o e-mail de alguém
            ttl=max(60, int(segundos)), headers={'Urgency': 'high'}, timeout=ESPERA,
        )
    except WebPushException as erro:
        situacao = erro.response.status_code if erro.response is not None else None
        if situacao in (404, 410):
            return False
        logger.warning('Aviso recusado pelo serviço de notificações (%s).', situacao)
    except Exception:
        logger.exception('Um aviso não saiu.')
    return True
