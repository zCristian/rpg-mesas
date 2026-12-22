"""O QR code do check-in, em SVG.

SVG porque fica nítido em qualquer tamanho, na tela do celular e impresso, e
porque não precisa do Pillow (a biblioteca de imagens do Python). O fundo é
branco: o fundo do site é bege, e o leitor do celular precisa de contraste.
"""

import qrcode
import qrcode.image.svg
from django.utils.safestring import mark_safe


def svg(endereco):
    """O <svg> do QR que leva a `endereco` (a página de check-in da mesa)."""
    qr = qrcode.QRCode(image_factory=qrcode.image.svg.SvgPathFillImage)
    qr.add_data(endereco)
    qr.make(fit=True)
    imagem = qr.make_image(attrib={'class': 'qr-imagem', 'role': 'img', 'aria-label': 'QR code do check-in'})
    # O SVG é gerado aqui, a partir de um endereço do próprio site: pode ir
    # direto para a página, sem o escape automático dos templates.
    return mark_safe(imagem.to_string(encoding='unicode'))
