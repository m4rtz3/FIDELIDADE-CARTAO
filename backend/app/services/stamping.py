"""
O coração da plataforma. Tudo que autoriza um carimbo passa por aqui.

Regras que este módulo garante, em ordem:
  1. o token existe, não expirou e não foi consumido (consumo atômico)
  2. o token pertence à mesma loja do cartão
  3. o cartão está ativo e não venceu
  4. o cooldown entre carimbos foi respeitado
  5. o teto diário não foi estourado
  6. o evento entra no ledger com seq único (colisão = retry)
  7. o cache de saldo é reescrito na MESMA transação
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import BadRequest, Conflict, NotFound, TooManyRequests
from app.core.security import (
    decode_customer_qr,
    hash_stamp_token,
    normalizar_token,
    new_idempotency_key,
    new_stamp_token,
    verify_rotating_code,
)
from app.db.session import set_tenant_scope
from app.models.catalog import CardTemplateVersion
from app.models.enums import CustomerCardStatus, StampMode, StampSource, TokenMode
from app.models.loyalty import Customer, CustomerCard, StampEvent, StampToken
from app.schemas.api import StampResult

settings = get_settings()


# --------------------------------------------------------------------------
# Emissão de token (modo STORE_QR)
# --------------------------------------------------------------------------
async def issue_store_token(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    staff_user_id: uuid.UUID,
    card_id: uuid.UUID | None = None,
    template_version_id: uuid.UUID | None = None,
) -> tuple[str, StampToken]:
    plain, token_hash = new_stamp_token()
    expires_at = datetime.now(UTC) + timedelta(seconds=settings.store_qr_ttl_seconds)

    token = StampToken(
        token_hash=token_hash,
        tenant_id=tenant_id,
        mode=TokenMode.STORE_QR,
        issued_by_user_id=staff_user_id,
        card_id=card_id,
        template_version_id=template_version_id,
        expires_at=expires_at,
    )
    session.add(token)
    await session.flush()
    return plain, token


# --------------------------------------------------------------------------
# Consumo do token pelo cliente (modo STORE_QR)
# --------------------------------------------------------------------------
async def redeem_store_token(
    session: AsyncSession,
    customer_id: uuid.UUID,
    card_id: uuid.UUID,
    plain_token: str,
    idempotency_key: str | None = None,
) -> StampResult:
    # Duas formas do mesmo token: como veio e normalizada (sem hifen, maiuscula).
    #
    # O codigo curto e EXIBIDO formatado (37MJM-FQGS4) mas gravado sem hifen.
    # Tokens antigos, longos, sao base64url — sensiveis a caixa e podem conter
    # hifen de verdade, entao nao da para normalizar sempre. Tentamos os dois.
    candidatos = [plain_token.strip()]
    normalizado = normalizar_token(plain_token)
    if normalizado and normalizado != candidatos[0]:
        candidatos.append(normalizado)

    now = datetime.now(UTC)

    # O cartão é do cliente? (sessão está escopada em app.customer_id)
    card = await _load_customer_card(session, card_id, customer_id)

    # A escrita no ledger é tenant-scoped no RLS. O token emitido pela loja é
    # justamente a prova de que a loja autorizou — então elevamos o escopo
    # para o tenant do cartão, e só para ele.
    await set_tenant_scope(session, card.tenant_id)

    # Consumo atômico: quem perder a corrida vê rowcount 0.
    row = None
    token_hash = hash_stamp_token(candidatos[0])
    for candidato in candidatos:
        token_hash = hash_stamp_token(candidato)
        result = await session.execute(
            update(StampToken)
            .where(
                StampToken.token_hash == token_hash,
                StampToken.consumed_at.is_(None),
                StampToken.expires_at > now,
                StampToken.tenant_id == card.tenant_id,
            )
            .values(consumed_at=now, consumed_by_card_id=card.id)
            .returning(StampToken.id, StampToken.card_id)
        )
        row = result.first()
        if row is not None:
            break
    if row is None:
        # Distingue "já usei" de "não existe" só o suficiente para o front
        # dar uma mensagem útil, sem virar oráculo de tokens válidos.
        existing = await session.scalar(
            select(StampToken).where(
                StampToken.token_hash.in_([hash_stamp_token(c) for c in candidatos])
            )
        )
        if existing is None:
            raise NotFound("QR invalido", code="token_invalid")
        if existing.consumed_at is not None:
            raise Conflict("este QR ja foi usado", code="token_consumed")
        raise BadRequest("QR expirado, peca outro ao atendente", code="token_expired")

    token_id, token_card_id = row
    # Token emitido para um cartão específico não serve para outro.
    if token_card_id is not None and token_card_id != card.id:
        raise BadRequest("QR emitido para outro cartao", code="token_card_mismatch")

    return await _apply_stamp(
        session,
        card=card,
        source=StampSource.STORE_QR,
        token_id=token_id,
        staff_user_id=None,
        idempotency_key=idempotency_key or new_idempotency_key(),
    )


# --------------------------------------------------------------------------
# Loja escaneia o QR rotativo do cliente (modo CUSTOMER_QR)
# --------------------------------------------------------------------------
async def _resolver_codigo_do_cliente(
    session: AsyncSession, tenant_id: uuid.UUID, entrada: str
) -> tuple[uuid.UUID, str]:
    """
    Descobre de qual cartao e o codigo que o atendente digitou.

    Duas formas chegam aqui:

    1. O payload do QR (`FC1.<base64>`), que ja carrega o card_id dentro. E o
       caminho normal, de quando o atendente escaneia.

    2. So os 8 digitos que aparecem na tela do cliente. Estes NAO dizem de qual
       cartao sao — o codigo e derivado de (segredo do cliente + card_id), e
       sem o card_id nao da para verificar. Entao procuramos entre os cartoes
       ATIVOS desta loja qual deles produz esse codigo agora.

    A busca e O(n) nos cartoes ativos da loja, mas cada teste e um HMAC — para
    uma loja com milhares de clientes ainda sao milissegundos. Se um dia isso
    pesar, o caminho e o atendente escanear em vez de digitar, que resolve em
    O(1) porque o card_id vem no proprio QR.
    """
    entrada = (entrada or "").strip()

    # Caminho 1: payload completo.
    if entrada.startswith("FC1."):
        try:
            return decode_customer_qr(entrada)
        except Exception:
            raise BadRequest("QR nao reconhecido", code="payload_invalid") from None

    # Caminho 2: so os digitos.
    digitos = entrada.replace("-", "").replace(" ", "")
    if not digitos.isdigit():
        raise BadRequest(
            "Codigo nao reconhecido. Escaneie o QR do cliente ou digite os "
            "numeros que aparecem embaixo dele.",
            code="payload_invalid",
        )

    ativos = (
        await session.scalars(
            select(CustomerCard).where(
                CustomerCard.tenant_id == tenant_id,
                CustomerCard.status == CustomerCardStatus.ACTIVE,
            )
        )
    ).all()

    for card in ativos:
        customer = await session.get(Customer, card.customer_id)
        if customer is None or customer.rotating_secret is None:
            continue
        if verify_rotating_code(customer.rotating_secret, card.id, digitos):
            return card.id, digitos

    raise NotFound(
        "Codigo invalido ou expirado. Peca ao cliente para mostrar o codigo de novo.",
        code="code_invalid",
    )



async def scan_customer_code(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    staff_user_id: uuid.UUID,
    payload: str,
    idempotency_key: str | None = None,
    purchase_cents: int | None = None,
) -> StampResult:
    card_id, code = await _resolver_codigo_do_cliente(session, tenant_id, payload)

    card = await session.get(CustomerCard, card_id)
    # RLS já barra cartão de outra loja, mas a checagem explícita dá um erro
    # decente em vez de "não encontrado" genérico.
    if card is None or card.tenant_id != tenant_id:
        raise NotFound("cartao nao encontrado nesta loja", code="card_not_found")

    customer = await session.get(Customer, card.customer_id)
    if customer is None or customer.rotating_secret is None:
        raise BadRequest("cliente sem codigo rotativo ativo", code="no_rotating_secret")

    if not verify_rotating_code(customer.rotating_secret, card.id, code):
        raise BadRequest("codigo expirado ou invalido", code="code_invalid")

    context = {"purchase_cents": purchase_cents} if purchase_cents is not None else {}
    return await _apply_stamp(
        session,
        card=card,
        source=StampSource.CUSTOMER_QR,
        token_id=None,
        staff_user_id=staff_user_id,
        idempotency_key=idempotency_key or new_idempotency_key(),
        context=context,
    )


# --------------------------------------------------------------------------
# Carimbo manual (auditável)
# --------------------------------------------------------------------------
async def stamp_manually(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    staff_user_id: uuid.UUID,
    card_id: uuid.UUID,
    reason: str | None = None,
) -> StampResult:
    card = await session.get(CustomerCard, card_id)
    if card is None or card.tenant_id != tenant_id:
        raise NotFound("cartao nao encontrado", code="card_not_found")

    return await _apply_stamp(
        session,
        card=card,
        source=StampSource.MANUAL,
        token_id=None,
        staff_user_id=staff_user_id,
        idempotency_key=new_idempotency_key(),
        context={"reason": reason} if reason else {},
        skip_cooldown=True,  # decisão consciente do atendente
    )


# --------------------------------------------------------------------------
# Núcleo
# --------------------------------------------------------------------------
async def _load_customer_card(
    session: AsyncSession, card_id: uuid.UUID, customer_id: uuid.UUID
) -> CustomerCard:
    card = await session.get(CustomerCard, card_id)
    if card is None or card.customer_id != customer_id:
        raise NotFound("cartao nao encontrado", code="card_not_found")
    return card


async def _apply_stamp(
    session: AsyncSession,
    *,
    card: CustomerCard,
    source: StampSource,
    token_id: uuid.UUID | None,
    staff_user_id: uuid.UUID | None,
    idempotency_key: str,
    context: dict | None = None,
    skip_cooldown: bool = False,
) -> StampResult:
    now = datetime.now(UTC)
    version = await session.get(CardTemplateVersion, card.template_version_id)
    if version is None:
        raise NotFound("versao do cartao nao encontrada", code="version_not_found")

    # --- Estado do cartão ---
    if card.status == CustomerCardStatus.REDEEMED:
        raise Conflict("cartao ja foi resgatado", code="card_redeemed")
    if card.status == CustomerCardStatus.EXPIRED:
        raise Conflict("cartao expirado", code="card_expired")
    if card.expires_at is not None and card.expires_at <= now:
        card.status = CustomerCardStatus.EXPIRED
        await session.flush()
        raise Conflict("cartao expirado", code="card_expired")
    if card.stamp_balance >= version.stamp_goal:
        raise Conflict(
            "cartao ja esta completo, resgate o premio", code="card_already_complete"
        )

    # --- Idempotência: mesmo key = mesma resposta, sem carimbo novo ---
    existing = await session.scalar(
        select(StampEvent).where(
            StampEvent.tenant_id == card.tenant_id,
            StampEvent.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        return _result(card, version, source, already_applied=True)

    # --- Cooldown ---
    if not skip_cooldown and version.stamp_cooldown_seconds > 0 and card.last_stamped_at:
        elapsed = (now - card.last_stamped_at).total_seconds()
        if elapsed < version.stamp_cooldown_seconds:
            faltam = int(version.stamp_cooldown_seconds - elapsed)
            raise TooManyRequests(
                f"aguarde {faltam}s para o proximo carimbo neste cartao",
                code="cooldown_active",
            )

    # --- Teto diário ---
    if version.max_stamps_per_day is not None:
        hoje = await session.scalar(
            select(func.count())
            .select_from(StampEvent)
            .where(
                StampEvent.card_id == card.id,
                StampEvent.delta > 0,
                StampEvent.created_at >= now - timedelta(days=1),
            )
        )
        if (hoje or 0) >= version.max_stamps_per_day:
            raise TooManyRequests(
                "limite diario de carimbos atingido", code="daily_limit_reached"
            )

    # --- Ledger, com retry na colisão de seq ---
    delta = 1
    for tentativa in range(3):
        next_seq = (
            await session.scalar(
                select(func.coalesce(func.max(StampEvent.seq), 0) + 1).where(
                    StampEvent.card_id == card.id
                )
            )
        ) or 1
        savepoint = await session.begin_nested()
        try:
            session.add(
                StampEvent(
                    card_id=card.id,
                    tenant_id=card.tenant_id,
                    seq=next_seq,
                    delta=delta,
                    source=source,
                    staff_user_id=staff_user_id,
                    token_id=token_id,
                    idempotency_key=idempotency_key,
                    context=context or {},
                )
            )
            await savepoint.commit()
            break
        except IntegrityError:
            await savepoint.rollback()
            if tentativa == 2:
                raise Conflict(
                    "carimbo concorrente, tente de novo", code="stamp_conflict"
                ) from None

    # --- Cache do saldo: recalculado do ledger, nunca incrementado às cegas ---
    balance = await session.scalar(
        select(func.coalesce(func.sum(StampEvent.delta), 0)).where(
            StampEvent.card_id == card.id
        )
    )
    card.stamp_balance = int(balance or 0)
    card.last_stamped_at = now
    if card.stamp_balance >= version.stamp_goal:
        card.status = CustomerCardStatus.COMPLETED
        card.completed_at = now
    await session.flush()

    return _result(card, version, source)


def _result(
    card: CustomerCard,
    version: CardTemplateVersion,
    source: StampSource,
    already_applied: bool = False,
) -> StampResult:
    return StampResult(
        card_id=card.id,
        stamp_balance=card.stamp_balance,
        stamp_goal=version.stamp_goal,
        status=card.status,
        completed=card.stamp_balance >= version.stamp_goal,
        reward_label=version.reward_label,
        source=source,
        already_applied=already_applied,
    )


async def recompute_balance(session: AsyncSession, card_id: uuid.UUID) -> int:
    """Reconcilia o cache com o ledger. Use num job noturno."""
    balance = await session.scalar(
        select(func.coalesce(func.sum(StampEvent.delta), 0)).where(
            StampEvent.card_id == card_id
        )
    )
    await session.execute(
        text("UPDATE customer_cards SET stamp_balance = :b WHERE id = :id"),
        {"b": int(balance or 0), "id": card_id},
    )
    return int(balance or 0)