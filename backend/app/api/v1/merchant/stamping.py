from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Request
from sqlalchemy import select

from app.api.deps import SessionDep, StaffDep
from app.core.config import get_settings
from app.core.exceptions import BadRequest, Conflict, NotFound
from app.core.rate_limit import ip_do_pedido, verificar
from app.core.security import formatar_token
from app.models.catalog import CardTemplateVersion
from app.models.enums import CustomerCardStatus, StampMode
from app.models.loyalty import CustomerCard, Redemption
from app.schemas.api import (
    ScanRequest,
    StampResult,
    StampTokenOut,
    StampTokenRequest,
)
from app.services import stamping
from app.services.qr import qr_svg

router = APIRouter(prefix="/stamping", tags=["merchant:stamping"])
settings = get_settings()


@router.post("/tokens", response_model=StampTokenOut, status_code=201)
async def issue_token(
    payload: StampTokenRequest, principal: StaffDep, session: SessionDep
) -> StampTokenOut:
    """
    Modo STORE_QR: o atendente gera este QR depois da compra e o cliente
    escaneia. Vale 120s, uma vez só.
    """
    if payload.card_id is not None:
        card = await session.get(CustomerCard, payload.card_id)
        if card is None or card.tenant_id != principal.tenant_id:
            raise NotFound("cartao nao encontrado", code="card_not_found")
        await _assert_mode(session, card.template_version_id, StampMode.STORE_QR)

    plain, token = await stamping.issue_store_token(
        session,
        tenant_id=principal.tenant_id,
        staff_user_id=principal.user_id,
        card_id=payload.card_id,
        template_version_id=payload.template_version_id,
    )
    # O QR carrega uma URL, nao o token cru.
    #
    # Simetrico ao QR do cliente: quem escaneia aqui e o CLIENTE, com a camera
    # do celular dele — e camera so abre link. A URL aponta para o app do
    # cliente, que ja abre na tela de aplicar o carimbo.
    url = f"{settings.url_do_app_do_cliente}/carimbar/{plain}"

    return StampTokenOut(
        token=plain,
        codigo=formatar_token(plain),
        url=url,
        qr_svg=qr_svg(url),
        expires_at=token.expires_at,
        expires_in_seconds=settings.store_qr_ttl_seconds,
    )


@router.post("/scan", response_model=StampResult)
async def scan(
    payload: ScanRequest, principal: StaffDep, session: SessionDep, request: Request
) -> StampResult:
    """
    Modo CUSTOMER_QR: o atendente escaneia o QR rotativo do cliente.

    Mais seguro que o STORE_QR — o código nasce e morre no servidor e muda a
    cada 30s, então print de tela não vira carimbo depois.
    """
    # O codigo do cliente tem 8 digitos. Sem limite, 10^8 combinacoes caem
    # rapido diante de milhares de tentativas por segundo — e o limite que
    # mantem o espaco de busca fora de alcance dentro da janela de validade.
    verificar("carimbo", f"{principal.tenant_id}|{ip_do_pedido(request)}")

    return await stamping.scan_customer_code(
        session,
        tenant_id=principal.tenant_id,
        staff_user_id=principal.user_id,
        payload=payload.payload,
        idempotency_key=payload.idempotency_key,
        purchase_cents=payload.purchase_cents,
    )


@router.post("/cards/{card_id}/manual", response_model=StampResult)
async def manual_stamp(
    card_id: uuid.UUID, principal: StaffDep, session: SessionDep, reason: str | None = None
) -> StampResult:
    """Escape hatch para quando o celular do cliente morreu. Fica no ledger
    com o nome de quem carimbou."""
    return await stamping.stamp_manually(
        session,
        tenant_id=principal.tenant_id,
        staff_user_id=principal.user_id,
        card_id=card_id,
        reason=reason,
    )


@router.post("/cards/{card_id}/redeem", status_code=201)
async def redeem(
    card_id: uuid.UUID, principal: StaffDep, session: SessionDep, notes: str | None = None
) -> dict:
    card = await session.get(CustomerCard, card_id)
    if card is None or card.tenant_id != principal.tenant_id:
        raise NotFound("cartao nao encontrado", code="card_not_found")
    if card.status == CustomerCardStatus.REDEEMED:
        raise Conflict("premio ja resgatado", code="already_redeemed")

    version = await session.get(CardTemplateVersion, card.template_version_id)
    assert version is not None
    if card.stamp_balance < version.stamp_goal:
        raise BadRequest(
            f"cartao incompleto: {card.stamp_balance}/{version.stamp_goal}",
            code="card_incomplete",
        )

    session.add(
        Redemption(
            card_id=card.id,
            tenant_id=card.tenant_id,
            reward_label=version.reward_label,
            staff_user_id=principal.user_id,
            notes=notes,
        )
    )
    card.status = CustomerCardStatus.REDEEMED
    await session.flush()
    return {"card_id": str(card.id), "reward_label": version.reward_label, "redeemed": True}


@router.get("/cards/{card_id}")
async def card_detail(
    card_id: uuid.UUID, principal: StaffDep, session: SessionDep
) -> dict:
    """Consulta de balcão: o atendente confere o saldo antes de carimbar."""
    card = await session.get(CustomerCard, card_id)
    if card is None or card.tenant_id != principal.tenant_id:
        raise NotFound("cartao nao encontrado", code="card_not_found")
    version = await session.get(CardTemplateVersion, card.template_version_id)
    assert version is not None
    return {
        "card_id": str(card.id),
        "status": card.status.value,
        "stamp_balance": card.stamp_balance,
        "stamp_goal": version.stamp_goal,
        "reward_label": version.reward_label,
        "last_stamped_at": card.last_stamped_at,
        "expires_at": card.expires_at,
    }


async def _assert_mode(
    session: SessionDep, version_id: uuid.UUID, wanted: StampMode
) -> None:
    version = await session.get(CardTemplateVersion, version_id)
    if version is None:
        raise NotFound("versao nao encontrada", code="version_not_found")
    if version.stamp_mode not in (wanted, StampMode.BOTH):
        raise BadRequest(
            f"este cartao nao aceita o modo {wanted.value}", code="stamp_mode_disabled"
        )
