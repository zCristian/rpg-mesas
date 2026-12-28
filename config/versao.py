"""A versão do site, escrita no rodapé de todas as páginas.

VERSAO sobe à mão, no commit que leva a novidade para a `main`: o segundo número
para novidade (1.1), o terceiro para correção (1.0.1). Ao lado dela vai o commit
publicado, que o Railway informa sozinho (no celular ele não aparece, por falta de
espaço); fora do Railway, o rodapé diz "teste".
"""

import os

VERSAO = '1.15.1'


def versao_do_site():
    if not os.environ.get('RAILWAY_PUBLIC_DOMAIN'):
        return {'numero': f'{VERSAO} · teste', 'commit': ''}
    return {'numero': VERSAO, 'commit': os.environ.get('RAILWAY_GIT_COMMIT_SHA', '')[:7]}


def versao(request):
    """Variável que todos os templates recebem (TEMPLATES → context_processors)."""
    return {'versao_do_site': versao_do_site()}
