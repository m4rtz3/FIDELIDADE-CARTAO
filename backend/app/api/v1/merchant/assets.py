from __future__ import annotations

import uuid

from fastapi import APIRouter, File, Response, UploadFile
from sqlalchemy import select

from app.api.deps import AdminDep, MerchantDep, SessionDep
from app.core.exceptions import BadRequest, NotFound
from app.models.asset import Asset
from app.schemas.api import AssetOut
from app.services import assets as assets_service

router = APIRouter(prefix="/assets", tags=["merchant:assets"])


@router.get("", response_model=list[AssetOut])
async def listar(principal: MerchantDep, session: SessionDep) -> list[AssetOut]:
    """Biblioteca de imagens da loja. O RLS ja filtra por tenant."""
    linhas = await session.scalars(
        select(Asset).order_by(Asset.created_at.desc()).limit(200)
    )
    return [AssetOut.model_validate(a) for a in linhas.all()]


@router.post("", response_model=AssetOut, status_code=201)
async def enviar(
    principal: AdminDep, session: SessionDep, file: UploadFile = File(...)
) -> AssetOut:
    """
    Upload de imagem.

    O content-type que o navegador manda e ignorado: quem decide o formato sao
    os bytes do arquivo. SVG passa por sanitizacao antes de tocar o disco.
    """
    conteudo = await file.read()
    if len(conteudo) > assets_service.TAMANHO_MAXIMO:
        raise BadRequest("Arquivo muito grande.", code="arquivo_grande")

    meta = assets_service.processar(conteudo, file.filename or "imagem")

    asset = Asset(
        id=meta["id"],
        tenant_id=principal.tenant_id,
        storage_name=meta["storage_name"],
        original_name=meta["original_name"],
        content_type=meta["content_type"],
        size_bytes=meta["size_bytes"],
        width=meta["width"],
        height=meta["height"],
        uploaded_by_user_id=principal.user_id,
    )
    session.add(asset)
    await session.flush()
    return AssetOut.model_validate(asset)


# response_class=Response e obrigatorio com 204: o JSONResponse padrao do
# FastAPI implica corpo, e 204 nao pode ter corpo.
@router.delete("/{asset_id}", status_code=204, response_class=Response)
async def remover(
    asset_id: uuid.UUID, principal: AdminDep, session: SessionDep
) -> Response:
    asset = await session.get(Asset, asset_id)
    if asset is None or asset.tenant_id != principal.tenant_id:
        raise NotFound("imagem nao encontrada", code="asset_not_found")

    # Cartoes ja publicados podem referenciar este asset pelo id no design.
    # Remover o arquivo quebraria o cartao de quem ja aderiu — por isso apaga
    # so o registro e o arquivo, e o renderer mostra o placeholder.
    assets_service.remover_arquivo(asset.storage_name)
    await session.delete(asset)
    return Response(status_code=204)
