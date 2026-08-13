from __future__ import annotations

import uuid

from fastapi import APIRouter, Request
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import CustomerDep, SessionDep
from app.core.config import get_settings
from app.core.exceptions import BadRequest, NotFound
from app.core.rate_limit import ip_do_pedido, verificar
from app.core.security import encode_customer_qr, rotating_code
from app.db.session import set_tenant_scope
from app.models.catalog import CardTemplateVersion
from app.models.enums import StampMode
from app.models.identity import Tenant
from app.models.loyalty import Customer, CustomerCard, StampEvent
from app.schemas.api import (
    CardDetail,
    CardOut,
    EnrollRequest,
    RedeemStampRequest,
    RotatingCodeOut,
    StampEventOut,
    StampResult,
)
from app.services import cards as cards_service
from app.services import stamping
from app.services.qr import qr_svg

router = APIRouter(prefix="/wallet", tags=["customer:wallet"])
settings = get_settings()


@router.post("/enroll", response_model=CardOut, status_code=201)
async def enroll(
    payload: EnrollRequest, principal: CustomerDep, session: SessionDep, request: Request
) -> CardOut:
    """Escaneou o QR do balcão. Idempotente: escanear de novo não duplica."""
    verificar("adesao", ip_do_pedido(request))

    card = await cards_service.enroll_customer(
        session, customer_id=principal.customer_id, code=payload.enrollment_code
    )
    return await _card_out(session, card)


@router.get("/cards", response_model=list[CardOut])
async def list_cards(principal: CustomerDep, session: SessionDep) -> list[CardOut]:
    """
    A carteira cruza lojas: o RLS aqui filtra por app.customer_id, não por
    tenant. Um login, cartões de todas as lojas.
    """
    cards = list(
        (
            await session.scalars(
                select(CustomerCard).order_by(CustomerCard.created_at.desc())
            )
        ).all()
    )
    return [await _card_out(session, c) for c in cards]


@router.get("/cards/{card_id}", response_model=CardDetail)
async def card_detail(
    card_id: uuid.UUID, principal: CustomerDep, session: SessionDep
) -> CardDetail:
    card = await _own_card(session, card_id, principal.customer_id)
    base = await _card_out(session, card)

    events = list(
        (
            await session.scalars(
                select(StampEvent)
                .where(StampEvent.card_id == card.id)
                .order_by(StampEvent.seq.desc())
                .limit(50)
            )
        ).all()
    )
    return CardDetail(
        **base.model_dump(),
        events=[StampEventOut.model_validate(e) for e in events],
    )


@router.get("/cards/{card_id}/rotating-code", response_model=RotatingCodeOut)
async def get_rotating_code(
    card_id: uuid.UUID, principal: CustomerDep, session: SessionDep
) -> RotatingCodeOut:
    """
    Modo CUSTOMER_QR: o cliente mostra este QR e o atendente escaneia.
    Muda a cada 30s; o front deve repolar antes de expirar.
    """
    card = await _own_card(session, card_id, principal.customer_id)
    version = await _version_of(session, card)
    if version.stamp_mode not in (StampMode.CUSTOMER_QR, StampMode.BOTH):
        raise BadRequest(
            "este cartao nao usa QR do cliente", code="stamp_mode_disabled"
        )

    customer = await session.get(Customer, principal.customer_id)
    if customer is None or customer.rotating_secret is None:
        raise BadRequest("codigo rotativo indisponivel", code="no_rotating_secret")

    import time

    period = settings.customer_qr_period_seconds
    code = rotating_code(customer.rotating_secret, card.id)
    payload = encode_customer_qr(card.id, code)

    # O QR codifica uma URL, nao o payload cru.
    #
    # Motivo: quem escaneia e o atendente, com a camera do proprio celular — e
    # camera de celular so sabe abrir link. Com URL, o atendente aponta a camera
    # e cai direto na tela de carimbo do painel, ja com o codigo preenchido.
    # O payload continua embutido, entao um leitor dedicado tambem funciona.
    url = f"{settings.url_do_painel}/carimbar/{payload}"

    return RotatingCodeOut(
        payload=payload,
        url=url,
        qr_svg=qr_svg(url),
        code=code,
        period_seconds=period,
        expires_in_seconds=int(period - (time.time() % period)),
    )


@router.post("/cards/{card_id}/stamp", response_model=StampResult)
async def apply_stamp(
    card_id: uuid.UUID,
    payload: RedeemStampRequest,
    principal: CustomerDep,
    session: SessionDep,
    request: Request,
) -> StampResult:
    """Modo STORE_QR: o cliente escaneou o QR que o atendente gerou."""
    # O codigo da loja tem 10 caracteres de um alfabeto de 32. O limite fecha
    # a porta para tentativa e erro dentro dos 120s de validade.
    verificar("carimbo", f"{principal.customer_id}|{ip_do_pedido(request)}")

    return await stamping.redeem_store_token(
        session,
        customer_id=principal.customer_id,
        card_id=card_id,
        plain_token=payload.token,
        idempotency_key=payload.idempotency_key,
    )


# --------------------------------------------------------------------------
async def _own_card(
    session: SessionDep, card_id: uuid.UUID, customer_id: uuid.UUID
) -> CustomerCard:
    card = await session.get(CustomerCard, card_id)
    if card is None or card.customer_id != customer_id:
        raise NotFound("cartao nao encontrado", code="card_not_found")
    return card


async def _version_of(session: SessionDep, card: CustomerCard) -> CardTemplateVersion:
    # A versão é tenant-scoped; o cliente lê via a policy pública de adesão,
    # mas versões arquivadas ficam fora dela. Elevar o escopo para o tenant do
    # próprio cartão do cliente é seguro e resolve os dois casos.
    await set_tenant_scope(session, card.tenant_id)
    version = await session.get(CardTemplateVersion, card.template_version_id)
    if version is None:
        raise NotFound("versao do cartao nao encontrada", code="version_not_found")
    return version


async def _card_out(session: SessionDep, card: CustomerCard) -> CardOut:
    version = await _version_of(session, card)
    tenant = await session.get(Tenant, card.tenant_id)
    return CardOut(
        id=card.id,
        status=card.status,
        stamp_balance=card.stamp_balance,
        stamp_goal=version.stamp_goal,
        reward_label=version.reward_label,
        tenant_name=tenant.trade_name if tenant else "",
        design=version.design,
        stamp_mode=version.stamp_mode,
        expires_at=card.expires_at,
        last_stamped_at=card.last_stamped_at,
    )
