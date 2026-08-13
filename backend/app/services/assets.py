"""
Upload de imagens para o editor.

SEGURANCA — por que isto nao e so "salvar o arquivo"

1. Extensao e content-type do navegador sao dados do cliente, nao prova de
   nada. A validacao usa os BYTES do arquivo (magic bytes).

2. SVG e codigo, nao imagem. Um .svg pode conter <script>, handlers onload,
   <foreignObject> com HTML e referencias a URLs externas. Servido do mesmo
   dominio, isso e XSS com sessao da loja. Por isso todo SVG passa por
   sanitizacao antes de tocar o disco, e a rota que serve manda
   Content-Security-Policy junto.

3. Nome de arquivo do usuario nunca vira caminho no disco (path traversal).
   O nome no disco e sempre <uuid>.<ext> derivado do tipo detectado.
"""

from __future__ import annotations

import re
import uuid
from pathlib import Path

from app.core.config import get_settings
from app.core.exceptions import BadRequest

settings = get_settings()

TAMANHO_MAXIMO = 2 * 1024 * 1024          # 2 MB
DIMENSAO_MAXIMA = 4000                     # px, para raster
SVG_TAMANHO_MAXIMO = 256 * 1024            # 256 KB — SVG legitimo de logo e pequeno

# (assinatura, content_type, extensao)
ASSINATURAS: list[tuple[bytes, str, str]] = [
    (b"\x89PNG\r\n\x1a\n", "image/png", "png"),
    (b"\xff\xd8\xff", "image/jpeg", "jpg"),
    (b"GIF87a", "image/gif", "gif"),
    (b"GIF89a", "image/gif", "gif"),
]


def _diretorio() -> Path:
    caminho = Path(settings.assets_dir)
    caminho.mkdir(parents=True, exist_ok=True)
    return caminho


# --------------------------------------------------------------------------
# Deteccao de tipo
# --------------------------------------------------------------------------
def detectar_tipo(conteudo: bytes) -> tuple[str, str]:
    """Devolve (content_type, extensao) a partir dos bytes. Nunca da extensao."""
    for assinatura, tipo, ext in ASSINATURAS:
        if conteudo.startswith(assinatura):
            return tipo, ext

    # WEBP: "RIFF" .... "WEBP"
    if conteudo[:4] == b"RIFF" and conteudo[8:12] == b"WEBP":
        return "image/webp", "webp"

    # SVG e texto: pode comecar com BOM, declaracao XML, comentario ou doctype.
    inicio = conteudo[:1024].lstrip(b"\xef\xbb\xbf").lstrip()
    if inicio.startswith(b"<?xml") or inicio.startswith(b"<svg") or inicio.startswith(b"<!DOCTYPE svg"):
        if b"<svg" in conteudo[:4096].lower():
            return "image/svg+xml", "svg"

    raise BadRequest(
        "Formato nao suportado. Envie PNG, JPEG, GIF, WEBP ou SVG.",
        code="formato_invalido",
    )


# --------------------------------------------------------------------------
# Sanitizacao de SVG
# --------------------------------------------------------------------------
_TAGS_PROIBIDAS = (
    "script", "foreignobject", "iframe", "embed", "object", "audio", "video",
    "animate", "animatetransform", "animatemotion", "set", "handler",
)

_PADRAO_TAG_PROIBIDA = re.compile(
    r"<\s*(" + "|".join(_TAGS_PROIBIDAS) + r")\b.*?(?:/\s*>|>.*?<\s*/\s*\1\s*>)",
    re.IGNORECASE | re.DOTALL,
)
_PADRAO_TAG_PROIBIDA_SOLTA = re.compile(
    r"<\s*/?\s*(" + "|".join(_TAGS_PROIBIDAS) + r")\b[^>]*>", re.IGNORECASE
)
# on-qualquer-coisa="..." — onload, onclick, onmouseover...
_PADRAO_HANDLER = re.compile(r"\son[a-z]+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", re.IGNORECASE)
# javascript:, data:text/html, vbscript:
_PADRAO_URL_PERIGOSA = re.compile(
    r"(href|xlink:href|src|from|to|values|style)\s*=\s*(\"|')\s*"
    r"(javascript|vbscript|data:text/html|data:application)[^\"']*(\"|')",
    re.IGNORECASE,
)
_PADRAO_ENTIDADE_EXTERNA = re.compile(r"<!ENTITY[^>]*>", re.IGNORECASE)
_PADRAO_DOCTYPE = re.compile(r"<!DOCTYPE[^>]*(\[[^\]]*\])?[^>]*>", re.IGNORECASE | re.DOTALL)
# url(...) apontando para fora
_PADRAO_URL_EXTERNA = re.compile(r"url\(\s*['\"]?\s*(https?:)?//", re.IGNORECASE)


def sanitizar_svg(conteudo: bytes) -> bytes:
    """
    Remove tudo que torna um SVG executavel.

    Abordagem: lista de bloqueio agressiva + rejeicao do arquivo quando sobra
    qualquer sinal suspeito. Nao aceita "quase limpo" — se o SVG precisa de
    script, ele nao serve como logo de cartao fidelidade.
    """
    try:
        texto = conteudo.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise BadRequest("SVG com codificacao invalida.", code="svg_invalido") from None

    original = texto

    # DOCTYPE com ENTITY permite XXE (ler arquivos do servidor).
    texto = _PADRAO_ENTIDADE_EXTERNA.sub("", texto)
    texto = _PADRAO_DOCTYPE.sub("", texto)
    texto = _PADRAO_TAG_PROIBIDA.sub("", texto)
    texto = _PADRAO_TAG_PROIBIDA_SOLTA.sub("", texto)
    texto = _PADRAO_HANDLER.sub("", texto)
    texto = _PADRAO_URL_PERIGOSA.sub("", texto)

    baixo = texto.lower()
    if "<svg" not in baixo:
        raise BadRequest("Arquivo nao parece um SVG valido.", code="svg_invalido")

    # Se sobrou qualquer vestigio, rejeita em vez de tentar limpar mais.
    for suspeito in ("javascript:", "<script", "onload=", "onerror=", "<!entity", "foreignobject"):
        if suspeito in baixo:
            raise BadRequest(
                "Este SVG contem conteudo executavel e nao pode ser usado. "
                "Exporte como PNG ou remova scripts do arquivo.",
                code="svg_perigoso",
            )

    if _PADRAO_URL_EXTERNA.search(texto):
        raise BadRequest(
            "Este SVG referencia arquivos externos. Exporte com tudo embutido.",
            code="svg_externo",
        )

    if texto != original:
        # Nao e erro — so registra que houve limpeza, util em auditoria.
        pass

    return texto.encode("utf-8")


# --------------------------------------------------------------------------
# Dimensoes
# --------------------------------------------------------------------------
def _dimensoes_raster(conteudo: bytes) -> tuple[int, int]:
    from io import BytesIO

    from PIL import Image

    try:
        with Image.open(BytesIO(conteudo)) as img:
            return img.width, img.height
    except Exception:
        raise BadRequest("Nao foi possivel ler a imagem.", code="imagem_invalida") from None


def _dimensoes_svg(conteudo: bytes) -> tuple[int | None, int | None]:
    texto = conteudo.decode("utf-8", errors="ignore")[:2048]
    viewbox = re.search(r'viewBox\s*=\s*["\']\s*[\d.\-]+\s+[\d.\-]+\s+([\d.]+)\s+([\d.]+)', texto)
    if viewbox:
        return int(float(viewbox.group(1))), int(float(viewbox.group(2)))
    largura = re.search(r'\bwidth\s*=\s*["\'](\d+)', texto)
    altura = re.search(r'\bheight\s*=\s*["\'](\d+)', texto)
    return (
        int(largura.group(1)) if largura else None,
        int(altura.group(1)) if altura else None,
    )


# --------------------------------------------------------------------------
# Entrada principal
# --------------------------------------------------------------------------
def processar(conteudo: bytes, nome_original: str) -> dict:
    """
    Valida, sanitiza e grava no disco.

    Devolve os metadados para o chamador persistir na tabela `assets`.
    """
    if not conteudo:
        raise BadRequest("Arquivo vazio.", code="arquivo_vazio")

    if len(conteudo) > TAMANHO_MAXIMO:
        raise BadRequest(
            f"Arquivo muito grande. O limite e {TAMANHO_MAXIMO // 1024 // 1024} MB.",
            code="arquivo_grande",
        )

    content_type, extensao = detectar_tipo(conteudo)

    if content_type == "image/svg+xml":
        if len(conteudo) > SVG_TAMANHO_MAXIMO:
            raise BadRequest(
                f"SVG muito grande. O limite e {SVG_TAMANHO_MAXIMO // 1024} KB.",
                code="svg_grande",
            )
        conteudo = sanitizar_svg(conteudo)
        largura, altura = _dimensoes_svg(conteudo)
    else:
        largura, altura = _dimensoes_raster(conteudo)
        if largura > DIMENSAO_MAXIMA or altura > DIMENSAO_MAXIMA:
            raise BadRequest(
                f"Imagem muito grande ({largura}x{altura}). "
                f"O maximo e {DIMENSAO_MAXIMA}px de lado.",
                code="dimensao_grande",
            )

    # Nome do usuario NUNCA vira caminho: evita path traversal.
    asset_id = uuid.uuid4()
    storage_name = f"{asset_id.hex}.{extensao}"
    (_diretorio() / storage_name).write_bytes(conteudo)

    return {
        "id": asset_id,
        "storage_name": storage_name,
        "original_name": (nome_original or "imagem")[:255],
        "content_type": content_type,
        "size_bytes": len(conteudo),
        "width": largura,
        "height": altura,
    }


def caminho_do_arquivo(storage_name: str) -> Path:
    """Resolve o caminho e garante que nao escapou do diretorio de assets."""
    base = _diretorio().resolve()
    caminho = (base / storage_name).resolve()
    if not str(caminho).startswith(str(base)):
        raise BadRequest("Caminho invalido.", code="caminho_invalido")
    return caminho


def remover_arquivo(storage_name: str) -> None:
    caminho = caminho_do_arquivo(storage_name)
    caminho.unlink(missing_ok=True)
