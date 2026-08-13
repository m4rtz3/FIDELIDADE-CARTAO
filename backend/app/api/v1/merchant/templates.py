from __future__ import annotations

import uuid

from fastapi import APIRouter

from app.api.deps import AdminDep, MerchantDep, SessionDep
from app.core.config import get_settings
from app.schemas.api import (
    EnrollmentQrOut,
    TemplateCreate,
    TemplateOut,
    VersionOut,
    VersionUpdate,
)
from app.services import cards as cards_service
from app.services.qr import qr_svg

router = APIRouter(prefix="/templates", tags=["merchant:templates"])
settings = get_settings()


@router.get("", response_model=list[TemplateOut])
async def list_templates(
    principal: MerchantDep, session: SessionDep, include_archived: bool = False
) -> list[TemplateOut]:
    templates = await cards_service.list_templates(
        session, principal.tenant_id, include_archived
    )
    return [TemplateOut.model_validate(t) for t in templates]


@router.post("", response_model=TemplateOut, status_code=201)
async def create_template(
    payload: TemplateCreate, principal: AdminDep, session: SessionDep
) -> TemplateOut:
    template, version = await cards_service.create_template(
        session,
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        name=payload.name,
        description=payload.description,
    )
    return TemplateOut(
        id=template.id,
        name=template.name,
        description=template.description,
        archived=template.archived,
        created_at=template.created_at,
        versions=[VersionOut.model_validate(version)],
    )


@router.patch("/versions/{version_id}", response_model=VersionOut)
async def save_draft(
    version_id: uuid.UUID,
    payload: VersionUpdate,
    principal: AdminDep,
    session: SessionDep,
) -> VersionOut:
    """Autosave do editor. Aceita atualização parcial."""
    version = await cards_service.update_draft(
        session, tenant_id=principal.tenant_id, version_id=version_id, payload=payload
    )
    return VersionOut.model_validate(version)


@router.post("/versions/{version_id}/duplicate", response_model=VersionOut, status_code=201)
async def duplicate_version(
    version_id: uuid.UUID, principal: AdminDep, session: SessionDep
) -> VersionOut:
    """Cria o próximo rascunho a partir desta versão — o jeito de 'editar' um
    cartão já publicado sem mexer nos cartões que já estão na rua."""
    version = await cards_service.new_draft_from(
        session, tenant_id=principal.tenant_id, version_id=version_id
    )
    return VersionOut.model_validate(version)


@router.post("/versions/{version_id}/publish", response_model=VersionOut)
async def publish(
    version_id: uuid.UUID, principal: AdminDep, session: SessionDep
) -> VersionOut:
    version = await cards_service.publish_version(
        session,
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        version_id=version_id,
    )
    return VersionOut.model_validate(version)


@router.get("/versions/{version_id}/enrollment-qr", response_model=EnrollmentQrOut)
async def enrollment_qr(
    version_id: uuid.UUID, principal: MerchantDep, session: SessionDep
) -> EnrollmentQrOut:
    """QR de adesão: estático, público, imprimível. Vive no balcão."""
    version = await cards_service._get_version(session, principal.tenant_id, version_id)
    if not version.enrollment_code:
        from app.core.exceptions import BadRequest

        raise BadRequest("publique o cartao para gerar o QR", code="not_published")

    url = f"{settings.url_do_app_do_cliente}/aderir/{version.enrollment_code}"
    return EnrollmentQrOut(
        enrollment_code=version.enrollment_code,
        enrollment_url=url,
        qr_svg=qr_svg(url),
    )
