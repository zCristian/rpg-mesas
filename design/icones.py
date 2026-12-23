"""Gera os ícones do aplicativo (PNG) a partir do logo
(design/logo/vai-rolar-aplicativo.svg).

    python design/icones.py

Rode de novo sempre que o desenho mudar. O fundo do desenho precisa ser da cor
FUNDO, porque os ícones "inteiros" (sem cantos arredondados) completam os cantos
com ela: o Android e o iPhone recortam na forma deles. Usa o Google Chrome.
"""

import subprocess
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
IMAGENS = RAIZ / 'static' / 'img'
FUNDO = '#6a3fd6'  # --rm-principal
ICONES = [  # arquivo, lado em pixels, inteiro
    ('icone-192.png', 192, False),
    ('icone-512.png', 512, False),
    ('icone-inteiro-512.png', 512, True),
    ('icone-inteiro-180.png', 180, True),  # o do iPhone (apple-touch-icon)
]

svg = (RAIZ / 'design' / 'logo' / 'vai-rolar-aplicativo.svg').read_text()
for arquivo, lado, inteiro in ICONES:
    fundo = FUNDO if inteiro else 'transparent'
    with tempfile.TemporaryDirectory() as pasta:
        pagina = Path(pasta) / 'icone.html'
        pagina.write_text(f'<!DOCTYPE html><style>html,body{{margin:0;background:{fundo}}}'
                          f'svg{{display:block;width:{lado}px;height:{lado}px}}</style>{svg}')
        subprocess.run([
            'google-chrome', '--headless=new', '--hide-scrollbars', '--force-device-scale-factor=1',
            '--default-background-color=00000000', f'--user-data-dir={pasta}/perfil',
            f'--window-size={lado},{lado}', f'--screenshot={IMAGENS / arquivo}', pagina.as_uri(),
        ], check=True, capture_output=True, timeout=60)
    print(arquivo)
