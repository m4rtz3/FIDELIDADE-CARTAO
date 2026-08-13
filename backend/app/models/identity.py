from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Timestamps, UUIDPk
from app.models.enums import (
    CnpjVerificationStatus,
    MembershipRole,
    TenantStatus,
    pg_enum,
)


class User(Base, UUIDPk, Timestamps):
    """
    Usuário do painel (pessoa física que opera a loja).

    Deliberadamente NÃO tem tenant_id: a mesma pessoa pode ter vários CNPJs.
    O vínculo é sempre via Membership.
    """

    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    email_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    memberships: Mapped[list["Membership"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class Tenant(Base, UUIDPk, Timestamps):
    """Estabelecimento. Raiz de todo isolamento de dados."""

    __tablename__ = "tenants"

    cnpj: Mapped[str] = mapped_column(String(14), nullable=False, unique=True)
    legal_name: Mapped[str] = mapped_column(String(200), nullable=False)
    trade_name: Mapped[str] = mapped_column(String(120), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    status: Mapped[TenantStatus] = mapped_column(
        pg_enum(TenantStatus, "tenant_status"),
        nullable=False,
        default=TenantStatus.ACTIVE,
    )
    timezone: Mapped[str] = mapped_column(
        String(64), nullable=False, default="America/Sao_Paulo"
    )

    # Verificacao do CNPJ na Receita. NAO_VERIFICADO significa que a consulta
    # externa falhou no cadastro — nao que o CNPJ seja falso.
    cnpj_status: Mapped[CnpjVerificationStatus] = mapped_column(
        pg_enum(CnpjVerificationStatus, "cnpj_verification_status"),
        nullable=False,
        default=CnpjVerificationStatus.NAO_VERIFICADO,
    )
    cnpj_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Razao social como consta na Receita (pode divergir do que foi digitado).
    official_name: Mapped[str | None] = mapped_column(String(200), nullable=True)

    memberships: Mapped[list["Membership"]] = relationship(
        back_populates="tenant", cascade="all, delete-orphan"
    )


class Membership(Base, UUIDPk, Timestamps):
    """Vínculo User <-> Tenant com papel. É aqui que a autorização começa."""

    __tablename__ = "memberships"
    __table_args__ = (
        UniqueConstraint("user_id", "tenant_id", name="uq_memberships_user_id_tenant_id"),
        Index("ix_memberships_tenant_id_role", "tenant_id", "role"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role: Mapped[MembershipRole] = mapped_column(
        pg_enum(MembershipRole, "membership_role"), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    user: Mapped[User] = relationship(back_populates="memberships")
    tenant: Mapped[Tenant] = relationship(back_populates="memberships")
