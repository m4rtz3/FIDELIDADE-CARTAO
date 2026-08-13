"""
Testes do upload de imagens.

    python -m scripts.test_assets

Foco em SVG: e o unico formato que e codigo, e o unico que pode virar XSS.
"""

from __future__ import annotations

import io
import sys
import tempfile

from app.core.exceptions import AppError

falhas: list[str] = []


def check(rotulo: str, condicao: bool, extra: str = "") -> None:
    print(("  [ok] " if condicao else "  [FALHOU] ") + rotulo + (f"  {extra}" if not condicao and extra else ""))
    if not condicao:
        falhas.append(rotulo)


def png(largura: int = 64, altura: int = 64) -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (largura, altura), (200, 60, 60)).save(buffer, format="PNG")
    return buffer.getvalue()


def jpeg() -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (32, 32), (30, 30, 120)).save(buffer, format="JPEG")
    return buffer.getvalue()


def gif() -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("P", (16, 16)).save(buffer, format="GIF")
    return buffer.getvalue()


SVG_LIMPO = b'''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 80">
  <rect width="120" height="80" fill="#2C2A6B" rx="8"/>
  <circle cx="60" cy="40" r="20" fill="#E0533D"/>
</svg>'''

MALICIOSOS = {
    "script inline": b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(document.cookie)</script></svg>',
    "onload no svg": b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"><rect width="10" height="10"/></svg>',
    "onerror em image": b'<svg xmlns="http://www.w3.org/2000/svg"><image href="x" onerror="alert(1)"/></svg>',
    "href javascript:": b'<svg xmlns="http://www.w3.org/2000/svg"><a href="javascript:alert(1)"><text>x</text></a></svg>',
    "foreignObject com HTML": b'<svg xmlns="http://www.w3.org/2000/svg"><foreignObject><body xmlns="http://www.w3.org/1999/xhtml"><script>alert(1)</script></body></foreignObject></svg>',
    "XXE via ENTITY": b'<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><svg xmlns="http://www.w3.org/2000/svg"><text>&xxe;</text></svg>',
    "animate com script": b'<svg xmlns="http://www.w3.org/2000/svg"><animate onbegin="alert(1)" attributeName="x"/></svg>',
    "url externa em style": b'<svg xmlns="http://www.w3.org/2000/svg"><rect style="fill:url(https://evil.example/x)" width="10" height="10"/></svg>',
}


def main() -> None:
    from app.core.config import get_settings

    # Grava num diretorio temporario para nao sujar o projeto.
    temporario = tempfile.mkdtemp()
    get_settings.cache_clear()
    import os

    os.environ["ASSETS_DIR"] = temporario
    get_settings.cache_clear()

    from app.services import assets

    print("\n== Deteccao de formato pelos BYTES ==")
    for rotulo, conteudo, esperado in [
        ("PNG", png(), "image/png"),
        ("JPEG", jpeg(), "image/jpeg"),
        ("GIF", gif(), "image/gif"),
        ("SVG", SVG_LIMPO, "image/svg+xml"),
    ]:
        tipo, _ = assets.detectar_tipo(conteudo)
        check(f"reconhece {rotulo}", tipo == esperado, tipo)

    try:
        assets.detectar_tipo(b"MZ\x90\x00executavel")
        check("rejeita executavel disfarcado", False, "aceitou")
    except AppError:
        check("rejeita executavel disfarcado", True)

    try:
        # PHP com extensao .png: a extensao mente, os bytes nao.
        assets.processar(b"<?php system($_GET['c']); ?>", "logo.png")
        check("rejeita PHP renomeado para .png", False, "aceitou")
    except AppError:
        check("rejeita PHP renomeado para .png", True)

    print("\n== SVG malicioso ==")
    for rotulo, conteudo in MALICIOSOS.items():
        try:
            resultado = assets.sanitizar_svg(conteudo)
            limpo = resultado.decode().lower()
            perigo = any(
                p in limpo
                for p in ("<script", "javascript:", "onload=", "onerror=", "onbegin=", "<!entity", "foreignobject")
            )
            check(f"neutraliza: {rotulo}", not perigo, resultado.decode()[:70])
        except AppError:
            check(f"neutraliza: {rotulo}", True)  # rejeitar tambem resolve

    print("\n== SVG legitimo continua funcionando ==")
    limpo = assets.sanitizar_svg(SVG_LIMPO)
    check("mantem o <svg>", b"<svg" in limpo)
    check("mantem as formas", b"<rect" in limpo and b"<circle" in limpo)
    check("mantem as cores", b"#2C2A6B" in limpo)

    print("\n== Limites ==")
    try:
        assets.processar(b"", "vazio.png")
        check("rejeita arquivo vazio", False)
    except AppError:
        check("rejeita arquivo vazio", True)

    try:
        assets.processar(b"\x89PNG\r\n\x1a\n" + b"x" * (3 * 1024 * 1024), "grande.png")
        check("rejeita arquivo acima de 2MB", False)
    except AppError:
        check("rejeita arquivo acima de 2MB", True)

    try:
        assets.processar(png(5000, 100), "larga.png")
        check("rejeita dimensao acima de 4000px", False)
    except AppError:
        check("rejeita dimensao acima de 4000px", True)

    print("\n== Gravacao ==")
    meta = assets.processar(png(120, 80), "Meu Logo (final).png")
    check("grava e devolve metadados", meta["content_type"] == "image/png")
    check("le as dimensoes reais", (meta["width"], meta["height"]) == (120, 80), str(meta))
    check(
        "nome no disco e uuid + extensao, nao o nome do usuario",
        meta["storage_name"].endswith(".png") and " " not in meta["storage_name"],
        meta["storage_name"],
    )
    check("guarda o nome original para exibir", meta["original_name"] == "Meu Logo (final).png")
    check("arquivo existe no disco", assets.caminho_do_arquivo(meta["storage_name"]).exists())

    print("\n== Path traversal ==")
    try:
        assets.caminho_do_arquivo("../../../etc/passwd")
        check("bloqueia caminho para fora do diretorio", False, "aceitou")
    except AppError:
        check("bloqueia caminho para fora do diretorio", True)

    meta_svg = assets.processar(SVG_LIMPO, "logo.svg")
    check("SVG limpo e aceito e gravado", meta_svg["content_type"] == "image/svg+xml")
    check("le dimensoes do viewBox", (meta_svg["width"], meta_svg["height"]) == (120, 80), str(meta_svg))

    print()
    if falhas:
        print(f"{len(falhas)} verificacao(oes) falharam.")
        sys.exit(1)
    print("Todas as verificacoes passaram.")


if __name__ == "__main__":
    main()
