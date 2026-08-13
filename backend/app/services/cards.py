from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import BadRequest, Conflict, NotFound
from app.core.security import new_enrollment_code
from app.db.session import set_tenant_scope
from app.models.catalog import CardTemplate, CardTemplateVersion
from app.models.enums import CustomerCardStatus, TemplateVersionStatus
from app.models.identity import Tenant
from app.models.loyalty import CustomerCard
from app.schemas.api import VersionUpdate
from app.schemas.design import CardDesign, default_design


# --------------------------------------------------------------------------
# Templates e rascunhos
# --------------------------------------------------------------------------
async def create_template(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    name: str,
    description: str | None = None,
) -> tuple[CardTemplate, CardTemplateVersion]:
    """Todo template nasce com um rascunho v1 já preenchido."""
    template = CardTemplate(
        tenant_id=tenant_id, name=name, description=description, created_by_user_id=user_id
    )
    session.add(template)
    await session.flush()

    version = CardTemplateVersion(
        template_id=template.id,
        tenant_id=tenant_id,
        version_no=1,
        status=TemplateVersionStatus.DRAFT,
        design=default_design().model_dump(by_alias=True, mode="json"),
        reward_label="Defina o premio",
    )
    session.add(version)
    await session.flush()
    return template, version


async def new_draft_from(
    session: AsyncSession, *, tenant_id: uuid.UUID, version_id: uuid.UUID
) -> CardTemplateVersion:
    """
    Duplica uma versão em um rascunho novo.

    É o caminho para "editar" um cartão já publicado: a versão publicada é
    congelada por trigger, então mudar regra significa criar a próxima versão.
    Quem já tem cartão continua na regra que aceitou.
    """
    origem = await _get_version(session, tenant_id, version_id)

    existente = await session.scalar(
        select(CardTemplateVersion).where(
            CardTemplateVersion.template_id == origem.template_id,
            CardTemplateVersion.status == TemplateVersionStatus.DRAFT,
        )
    )
    if existente is not None:
        raise Conflict(
            "ja existe um rascunho aberto para este cartao", code="draft_exists"
        )

    proximo = (
        await session.scalar(
            select(func.coalesce(func.max(CardTemplateVersion.version_no), 0) + 1).where(
                CardTemplateVersion.template_id == origem.template_id
            )
        )
    ) or 1

    draft = CardTemplateVersion(
        template_id=origem.template_id,
        tenant_id=tenant_id,
        version_no=proximo,
        status=TemplateVersionStatus.DRAFT,
        design=origem.design,
        stamp_goal=origem.stamp_goal,
        stamp_mode=origem.stamp_mode,
        stamp_cooldown_seconds=origem.stamp_cooldown_seconds,
        max_stamps_per_day=origem.max_stamps_per_day,
        card_validity_days=origem.card_validity_days,
        reward_label=origem.reward_label,
        rules=origem.rules,
    )
    session.add(draft)
    await session.flush()
    return draft


async def update_draft(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    version_id: uuid.UUID,
    payload: VersionUpdate,
) -> CardTemplateVersion:
    version = await _get_version(session, tenant_id, version_id)
    if version.status != TemplateVersionStatus.DRAFT:
        raise Conflict(
            "so rascunhos podem ser editados; crie uma nova versao",
            code="version_not_draft",
        )

    if payload.design is not None:
        version.design = payload.design.model_dump(by_alias=True, mode="json")
    if payload.rules is not None:
        version.rules = payload.rules.model_dump(mode="json")
    for campo in (
        "stamp_goal",
        "stamp_mode",
        "stamp_cooldown_seconds",
        "max_stamps_per_day",
        "card_validity_days",
        "reward_label",
    ):
        valor = getattr(payload, campo)
        if valor is not None:
            setattr(version, campo, valor)

    await session.flush()
    return version


async def publish_version(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    version_id: uuid.UUID,
) -> CardTemplateVersion:
    version = await _get_version(session, tenant_id, version_id)
    if version.status != TemplateVersionStatus.DRAFT:
        raise Conflict("esta versao ja foi publicada", code="already_published")

    # Publicar é irreversível: valida tudo antes.
    try:
        design = CardDesign.model_validate(version.design)
    except Exception as exc:
        raise BadRequest(f"design invalido: {exc}", code="invalid_design") from None
    if not design.has_stamp_grid():
        raise BadRequest(
            "o cartao precisa de uma grade de selos", code="missing_stamp_grid"
        )
    if version.reward_label.strip() in ("", "Defina o premio"):
        raise BadRequest("defina o premio antes de publicar", code="missing_reward")

    # Arquiva a publicada anterior — o índice parcial só permite uma.
    anterior = await session.scalar(
        select(CardTemplateVersion).where(
            CardTemplateVersion.template_id == version.template_id,
            CardTemplateVersion.status == TemplateVersionStatus.PUBLISHED,
        )
    )
    if anterior is not None:
        anterior.status = TemplateVersionStatus.ARCHIVED
        await session.flush()

    version.enrollment_code = version.enrollment_code or new_enrollment_code()
    version.status = TemplateVersionStatus.PUBLISHED
    version.published_at = datetime.now(UTC)
    version.published_by_user_id = user_id

    for _ in range(3):
        try:
            await session.flush()
            break
        except IntegrityError:
            version.enrollment_code = new_enrollment_code()
    return version


async def _get_version(
    session: AsyncSession, tenant_id: uuid.UUID, version_id: uuid.UUID
) -> CardTemplateVersion:
    version = await session.get(CardTemplateVersion, version_id)
    if version is None or version.tenant_id != tenant_id:
        raise NotFound("versao nao encontrada", code="version_not_found")
    return version


async def list_templates(
    session: AsyncSession, tenant_id: uuid.UUID, include_archived: bool = False
) -> list[CardTemplate]:
    stmt = (
        select(CardTemplate)
        .options(selectinload(CardTemplate.versions))
        .where(CardTemplate.tenant_id == tenant_id)
        .order_by(CardTemplate.created_at.desc())
    )
    if not include_archived:
        stmt = stmt.where(CardTemplate.archived.is_(False))
    return list((await session.scalars(stmt)).all())


# --------------------------------------------------------------------------
# Adesão do cliente
# --------------------------------------------------------------------------
async def resolve_enrollment_code(
    session: AsyncSession, code: str
) -> tuple[CardTemplateVersion, Tenant]:
    """
    Rota pública: qualquer um que escaneie o QR resolve o código.
    Só versões publicadas aparecem (policy card_template_versions_public_enrollment).
    """
    version = await session.scalar(
        select(CardTemplateVersion).where(
            CardTemplateVersion.enrollment_code == code.strip().upper(),
            CardTemplateVersion.status == TemplateVersionStatus.PUBLISHED,
        )
    )
    if version is None:
        raise NotFound("cartao nao encontrado ou fora do ar", code="enrollment_invalid")

    await set_tenant_scope(session, version.tenant_id)
    tenant = await session.get(Tenant, version.tenant_id)
    assert tenant is not None
    return version, tenant


async def enroll_customer(
    session: AsyncSession, *, customer_id: uuid.UUID, code: str
) -> CustomerCard:
    version, _ = await resolve_enrollment_code(session, code)

    existente = await session.scalar(
        select(CustomerCard).where(
            CustomerCard.customer_id == customer_id,
            CustomerCard.template_version_id == version.id,
            CustomerCard.status == CustomerCardStatus.ACTIVE,
        )
    )
    if existente is not None:
        return existente  # idempotente: escanear o QR de novo não duplica

    expires_at = (
        datetime.now(UTC) + timedelta(days=version.card_validity_days)
        if version.card_validity_days
        else None
    )
    card = CustomerCard(
        tenant_id=version.tenant_id,
        customer_id=customer_id,
        template_version_id=version.id,
        expires_at=expires_at,
    )
    session.add(card)
    await session.flush()
    return card
