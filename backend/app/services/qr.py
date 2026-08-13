"""Geracao de QR como SVG inline (sem PNG, sem arquivo, sem CDN)."""

from __future__ import annotations

import qrcode
import qrcode.image.svg


def qr_svg(data: str, box_size: int = 10, border: int = 2) -> str:
    """
    SVG como string, pronto pra jogar num <div dangerouslySetInnerHTML> ou
    num <img src="data:image/svg+xml;...">.

    ERROR_CORRECT_M aguenta QR sujo/amassado na tela do balcao sem inflar
    demais o tamanho.
    """
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=box_size,
        border=border,
    )
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(image_factory=qrcode.image.svg.SvgPathImage)
    return img.to_string(encoding="unicode")
