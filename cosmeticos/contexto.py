"""Variável que todos os templates recebem (TEMPLATES → context_processors)."""

from django.conf import settings


def cosmeticos(request):
    return {'cosmeticos_ligados': settings.COSMETICOS}
