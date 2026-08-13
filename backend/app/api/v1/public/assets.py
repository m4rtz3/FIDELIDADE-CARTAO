from __future__ import annotations

import uuid

from fastapi import APIRouter, Response
from fastapi.responses import FileResponse

from app.api.deps import PublicSessionDep
from app.core.exceptions import NotFound
from app.models.asset import Asset
from app.services import assets as assets_service

router = APIRouter(prefix="/assets", tags=["public"])

# Um SVG servido do mesmo dominio poderia executar script se aberto direto na
# barra de enderecos. Ja sanitizamos no upload; este CSP e a segunda barreira.
CSP_IMAGEM = (
    "default-src 'none'; style-src 'unsafe-inline'; img-src data:; "
    "sandbox; base-uri 'none'; form-action 'none'"
)


@router.get("/{asset_id}")
async def servir(asset_id: uuid.UUID, session: PublicSessionDep) -> Response:
    """
    Serve a imagem sem autenticacao.

    E publico de proposito: a imagem esta impressa num cartao fidelidade e
    aparece no app de qualquer cliente da loja. O que continua isolado por
    tenant e criar, listar e apagar.
    """
    asset = await session.get(Asset, asset_id)
    if asset is None:
        raise NotFound("imagem nao encontrada", code="asset_not_found")

    caminho = assets_service.caminho_do_arquivo(asset.storage_name)
    if not caminho.exists():
        raise NotFound("arquivo nao encontrado", code="asset_file_missing")

    return FileResponse(
        caminho,
        media_type=asset.content_type,
        headers={
            "Content-Security-Policy": CSP_IMAGEM,
            "X-Content-Type-Options": "nosniff",
            # Conteudo imutavel: o id muda a cada upload novo.
            "Cache-Control": "public, max-age=31536000, immutable",
        },
    )
