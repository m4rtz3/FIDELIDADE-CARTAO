from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import BadRequest, Conflict, Forbidden, Unauthorized
from app.services.cnpj_lookup import StatusConsulta, consultar as consultar_cnpj
from app.services import otp as otp_service
from app.core.security import (
    create_access_token,
    hash_password,
    new_rotating_secret,
    verify_password,
)
from app.db.session import set_customer_scope, set_tenant_scope
from app.models.enums import CnpjVerificationStatus, MembershipRole, TenantStatus
from app.models.identity import Membership, Tenant, User
from app.models.loyalty import Customer
from app.schemas.api import TenantSummary, TokenResponse

settings = get_settings()


def _slugify(value: str) -> str:
    base = "".join(c.lower() if c.isalnum() else "-" for c in value).strip("-")
    while "--" in base:
        base = base.replace("--", "-")
    return (base[:64] or "loja") + "-" + uuid.uuid4().hex[:6]


# --------------------------------------------------------------------------
# Painel da loja
# --------------------------------------------------------------------------
async def signup_merchant(
    session: AsyncSession,
    *,
    email: str,
    full_name: str,
    password: str,
    cnpj: str,
    legal_name: str,
    trade_name: str,
) -> tuple[User, Tenant]:
    existing = await session.scalar(select(User).where(User.email == email.lower()))
    if existing is not None:
        # Loja nova para quem já tem conta é um fluxo separado (create_tenant),
        # que exige estar autenticado. Aqui seria cadastro cego.
        raise Conflict("email ja cadastrado", code="email_taken")

    user = User(
        email=email.lower(),
        full_name=full_name,
        password_hash=hash_password(password),
    )
    session.add(user)
    await session.flush()

    tenant = await create_tenant(
        session, user_id=user.id, cnpj=cnpj, legal_name=legal_name, trade_name=trade_name
    )
    return user, tenant


async def create_tenant(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    cnpj: str,
    legal_name: str,
    trade_name: str,
) -> Tenant:
    """
    Passa pela função do banco: com FORCE RLS, INSERT ... RETURNING em tenants
    falha (a policy de SELECT roda sobre a linha retornada, e ainda não existe
    escopo). A função gera o UUID antes, seta o escopo e insere.
    """
    # Consulta a Receita. Bloqueia se o CNPJ nao existe ou esta irregular;
    # se a API estiver fora do ar, segue e marca o tenant como nao verificado.
    consulta = await consultar_cnpj(cnpj)
    if consulta.bloqueia_cadastro:
        raise BadRequest(
            consulta.mensagem or "CNPJ invalido para cadastro.",
            code="cnpj_rejeitado",
        )

    try:
        tenant_id = await session.scalar(
            text(
                "SELECT app_signup_tenant(:cnpj, :legal, :trade, :slug, :uid)"
            ).bindparams(
                cnpj=cnpj,
                legal=legal_name,
                trade=trade_name,
                slug=_slugify(trade_name),
                uid=user_id,
            )
        )
    except IntegrityError as exc:
        if "cnpj" in str(exc.orig).lower():
            raise Conflict("CNPJ ja cadastrado", code="cnpj_taken") from None
        raise

    await session.flush()
    tenant = await session.get(Tenant, tenant_id)
    assert tenant is not None

    if consulta.status is StatusConsulta.VERIFICADO:
        tenant.cnpj_status = CnpjVerificationStatus.VERIFICADO
        tenant.cnpj_verified_at = datetime.now(UTC)
        # A razao social da Receita manda: se a pessoa digitou diferente,
        # guardamos a oficial em separado em vez de sobrescrever o que ela quis.
        tenant.official_name = consulta.razao_social
    else:
        tenant.cnpj_status = CnpjVerificationStatus.NAO_VERIFICADO

    await session.flush()
    return tenant


async def _tenants_for_user(session: AsyncSession, user_id: uuid.UUID) -> list[TenantSummary]:
    """
    Lista as lojas da pessoa.

    Usa a funcao do banco em vez de um SELECT direto: `memberships` esta sob
    RLS e so aparece com `app.tenant_id` setado — mas no login e justamente o
    contrario, precisamos descobrir as lojas ANTES de escolher o escopo. Um
    SELECT aqui volta sempre vazio, e o login responde 403 "usuario sem loja"
    mesmo com a senha correta.
    """
    rows = (
        await session.execute(
            text(
                "SELECT id, trade_name, slug, role FROM app_user_tenants(:uid)"
            ).bindparams(uid=user_id)
        )
    ).all()
    return [
        TenantSummary(
            id=r.id, trade_name=r.trade_name, slug=r.slug, role=MembershipRole(r.role)
        )
        for r in rows
    ]


async def login_merchant(
    session: AsyncSession, *, email: str, password: str, tenant_id: uuid.UUID | None
) -> TokenResponse:
    user = await session.scalar(select(User).where(User.email == email.lower()))
    # Verifica a senha mesmo com usuário inexistente seria o ideal contra
    # timing attack; aqui a mensagem já é genérica nos dois casos.
    if user is None or not verify_password(password, user.password_hash):
        raise Unauthorized("email ou senha invalidos", code="invalid_credentials")
    if not user.is_active:
        raise Forbidden("conta desativada", code="account_disabled")

    tenants = await _tenants_for_user(session, user.id)
    if not tenants:
        raise Forbidden("usuario sem loja vinculada", code="no_tenant")

    if tenant_id is None:
        if len(tenants) > 1:
            # Não escolhe por conta própria: devolve as opções sem token.
            return TokenResponse(
                access_token="",
                expires_in=0,
                available_tenants=tenants,
            )
        chosen = tenants[0]
    else:
        match = [t for t in tenants if t.id == tenant_id]
        if not match:
            raise Forbidden("sem acesso a esta loja", code="tenant_forbidden")
        chosen = match[0]

    return _issue_merchant_token(user, chosen, tenants)


async def switch_tenant(
    session: AsyncSession, *, user_id: uuid.UUID, tenant_id: uuid.UUID
) -> TokenResponse:
    """Troca de loja sem pedir senha de novo — reemite o token."""
    user = await session.get(User, user_id)
    if user is None:
        raise Unauthorized()
    tenants = await _tenants_for_user(session, user_id)
    match = [t for t in tenants if t.id == tenant_id]
    if not match:
        raise Forbidden("sem acesso a esta loja", code="tenant_forbidden")
    return _issue_merchant_token(user, match[0], tenants)


def _issue_merchant_token(
    user: User, chosen: TenantSummary, tenants: list[TenantSummary]
) -> TokenResponse:
    token = create_access_token(
        user.id,
        "merchant",
        extra={"tid": str(chosen.id), "role": chosen.role.value if chosen.role else None},
    )
    return TokenResponse(
        access_token=token,
        expires_in=settings.access_token_ttl_minutes * 60,
        tenant=chosen,
        available_tenants=tenants,
    )


# --------------------------------------------------------------------------
# App do cliente
# --------------------------------------------------------------------------
async def authenticate_customer(
    session: AsyncSession,
    *,
    phone_e164: str | None,
    email: str | None,
    display_name: str | None,
    codigo: str | None = None,
) -> TokenResponse:
    """
    Login sem senha por telefone/e-mail.

    A busca-ou-criacao acontece TODA dentro de `app_register_customer`, no banco.
    Fazer aqui no Python nao funciona: a policy `customers_self` exige
    `app.customer_id`, que so existe DEPOIS de saber quem e a pessoa. Sem isso,
    a busca voltava vazia e o codigo tentava criar um cliente que ja existia —
    o primeiro login passava e o segundo estourava com chave duplicada.

    ATENCAO: em producao isto DEVE vir depois de um OTP verificado (SMS ou
    e-mail). Do jeito que esta, saber o telefone de alguem da acesso aos
    cartoes dessa pessoa. E a proxima peca a entrar aqui.
    """
    if not phone_e164 and not email:
        raise BadRequest("informe telefone ou email", code="missing_identifier")

    # Verificacao em duas etapas. Em producao isto nao e opcional: sem ela,
    # saber o telefone de alguem da acesso a carteira dessa pessoa.
    if settings.exigir_otp:
        if not codigo:
            raise BadRequest(
                "Informe o codigo que enviamos.", code="otp_obrigatorio"
            )
        await otp_service.verificar(session, phone_e164 or (email or "").lower(), codigo)

    customer_id = await session.scalar(
        text("SELECT app_register_customer(:phone, :email, :name)").bindparams(
            phone=phone_e164,
            email=email.lower() if email else None,
            name=display_name,
        )
    )
    if customer_id is None:
        raise BadRequest("nao foi possivel entrar", code="login_failed")

    # A funcao ja deixou o escopo setado na transacao.
    await set_customer_scope(session, customer_id)
    customer = await session.get(Customer, customer_id)
    if customer is None:
        raise BadRequest("nao foi possivel entrar", code="login_failed")

    if customer.rotating_secret is None:
        customer.rotating_secret = new_rotating_secret()
    if display_name and not customer.display_name:
        customer.display_name = display_name
    await session.flush()

    token = create_access_token(
        customer.id, "customer", ttl_minutes=settings.customer_token_ttl_minutes
    )
    return TokenResponse(
        access_token=token, expires_in=settings.customer_token_ttl_minutes * 60
    )


ROLE_RANK = {
    MembershipRole.VIEWER: 0,
    MembershipRole.STAFF: 1,
    MembershipRole.ADMIN: 2,
    MembershipRole.OWNER: 3,
}


def role_allows(role: MembershipRole, minimum: MembershipRole) -> bool:
    return ROLE_RANK[role] >= ROLE_RANK[minimum]


__all__ = [
    "authenticate_customer",
    "create_tenant",
    "login_merchant",
    "role_allows",
    "set_tenant_scope",
    "signup_merchant",
    "switch_tenant",
]
