"""
Dependências que amarram JWT -> escopo de RLS.

Regra de ouro: NENHUM router recebe uma sessão sem escopo definido. O escopo
sai sempre do token, nunca de um parâmetro da requisição — se o tenant_id
viesse do path ou do body, trocar o número na URL viraria acesso à loja alheia.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Forbidden, Unauthorized
from app.core.security import decode_access_token
from app.db.session import SessionLocal, clear_scope, set_customer_scope, set_tenant_scope
from app.models.enums import MembershipRole
from app.services.auth import role_allows


@dataclass(frozen=True)
class MerchantPrincipal:
    user_id: uuid.UUID
    tenant_id: uuid.UUID
    role: MembershipRole


@dataclass(frozen=True)
class CustomerPrincipal:
    customer_id: uuid.UUID


async def get_session() -> AsyncIterator[AsyncSession]:
    """Sessão transacional. Commit no fim, rollback em qualquer exceção."""
    async with SessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def get_public_session(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AsyncSession:
    """Rotas sem auth (login, cadastro, adesão): escopo explicitamente vazio."""
    await clear_scope(session)
    return session


def _bearer(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise Unauthorized("token ausente", code="missing_token")
    return authorization.split(" ", 1)[1].strip()


async def get_merchant(
    session: Annotated[AsyncSession, Depends(get_session)],
    authorization: Annotated[str | None, Header()] = None,
) -> MerchantPrincipal:
    try:
        claims = decode_access_token(_bearer(authorization), "merchant")
    except jwt.ExpiredSignatureError:
        raise Unauthorized("sessao expirada", code="token_expired") from None
    except jwt.PyJWTError:
        raise Unauthorized("token invalido", code="token_invalid") from None

    tid, role = claims.get("tid"), claims.get("role")
    if not tid or not role:
        raise Unauthorized("token sem loja vinculada", code="token_incomplete")

    principal = MerchantPrincipal(
        user_id=uuid.UUID(claims["sub"]),
        tenant_id=uuid.UUID(tid),
        role=MembershipRole(role),
    )
    # A partir daqui, o Postgres filtra tudo por esta loja.
    await set_customer_scope(session, None)
    await set_tenant_scope(session, principal.tenant_id)
    return principal


async def get_customer(
    session: Annotated[AsyncSession, Depends(get_session)],
    authorization: Annotated[str | None, Header()] = None,
) -> CustomerPrincipal:
    try:
        claims = decode_access_token(_bearer(authorization), "customer")
    except jwt.ExpiredSignatureError:
        raise Unauthorized("sessao expirada", code="token_expired") from None
    except jwt.PyJWTError:
        raise Unauthorized("token invalido", code="token_invalid") from None

    principal = CustomerPrincipal(customer_id=uuid.UUID(claims["sub"]))
    await set_tenant_scope(session, None)
    await set_customer_scope(session, principal.customer_id)
    return principal


def require_role(minimum: MembershipRole):
    """
    Guard por papel. `staff` carimba mas não publica cartão; `viewer` só lê.

    Isto é autorização de intenção — o RLS já garante o isolamento entre lojas
    mesmo se este guard falhar. São duas camadas independentes de propósito.
    """

    async def _guard(
        principal: Annotated[MerchantPrincipal, Depends(get_merchant)],
    ) -> MerchantPrincipal:
        if not role_allows(principal.role, minimum):
            raise Forbidden(
                f"esta acao exige papel {minimum.value} ou superior",
                code="insufficient_role",
            )
        return principal

    return _guard


SessionDep = Annotated[AsyncSession, Depends(get_session)]
PublicSessionDep = Annotated[AsyncSession, Depends(get_public_session)]
MerchantDep = Annotated[MerchantPrincipal, Depends(get_merchant)]
CustomerDep = Annotated[CustomerPrincipal, Depends(get_customer)]
StaffDep = Annotated[MerchantPrincipal, Depends(require_role(MembershipRole.STAFF))]
AdminDep = Annotated[MerchantPrincipal, Depends(require_role(MembershipRole.ADMIN))]
OwnerDep = Annotated[MerchantPrincipal, Depends(require_role(MembershipRole.OWNER))]
