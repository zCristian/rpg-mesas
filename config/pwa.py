"""O site como aplicativo no celular (PWA): o manifesto e o service worker.

Os dois ficam na raiz do endereço (config/urls.py) porque um service worker só
cuida das páginas que estão "abaixo" dele: em /static/js/, não veria a agenda.
"""

from django.http import HttpResponse, JsonResponse
from django.template.loader import render_to_string
from django.templatetags.static import static


def manifesto(request):
    """O que o celular precisa saber para instalar: nome, ícones, cores e por onde abrir."""
    return JsonResponse({
        'id': '/',  # a identidade do aplicativo: mudar isso é virar outro aplicativo
        'name': 'Vai Rolar',
        'short_name': 'Vai Rolar',
        'description': 'Mesas de RPG e jogos de tabuleiro nas lojas.',
        'lang': 'pt-BR',
        'start_url': '/',
        'scope': '/',
        'display': 'standalone',  # sem a barra do navegador
        # As cores de static/css/base/tokens.css: --rm-papel (a tela de abertura) e --rm-superficie (o topo).
        'background_color': '#f3f4f7',
        'theme_color': '#ffffff',
        # Os PNGs saem de design/logo/vai-rolar-aplicativo.svg pelo design/icones.py.
        'icons': [
            {'src': static('img/icone-192.png'), 'sizes': '192x192', 'type': 'image/png'},
            {'src': static('img/icone-512.png'), 'sizes': '512x512', 'type': 'image/png'},
            # "maskable": sem cantos, porque o Android recorta na forma dele (círculo, gota...).
            {'src': static('img/icone-inteiro-512.png'), 'sizes': '512x512', 'type': 'image/png', 'purpose': 'maskable'},
        ],
    }, content_type='application/manifest+json')


def service_worker(request):
    """O script que mostra a tela "Você está sem internet" e os avisos (contas/avisos.py). Ele leva a tela dentro
    dele: quando ela muda, o arquivo muda, e o navegador troca a versão sozinho."""
    script = render_to_string('pwa/sw.js', {
        'pagina': render_to_string('pwa/sem_internet.html'), 'icone': static('img/icone-192.png'),
    })
    return HttpResponse(script, content_type='text/javascript; charset=utf-8',
                        headers={'Cache-Control': 'no-cache'})
