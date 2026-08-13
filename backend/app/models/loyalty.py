from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Timestamps, UUIDPk
from app.models.enums import CustomerCardStatus, StampSource, TokenMode, pg_enum


class Customer(Base, UUIDPk, Timestamps):
    """
    Cliente final. Global (não tem tenant_id): a mesma pessoa pode ter cartão
    de várias lojas com um único login. O que é tenant-scoped é o CustomerCard.
    """

    __tablename__ = "customers"
    __table_args__ = (
        CheckConstraint(
            "phone_e164 IS NOT NULL OR email IS NOT NULL", name="needs_phone_or_email"
        ),
    )

    phone_e164: Mapped[str | None] = mapped_column(String(20), nullable=True, unique=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True, unique=True)
    display_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # Segredo do QR rotativo (tipo TOTP). Bytes crus, criptografado na app.
    rotating_secret: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)


class CustomerCard(Base, UUIDPk, Timestamps):
    """Instância do cartão na mão do cliente."""

    __tablename__ = "customer_cards"
    __table_args__ = (
        # Um cartão ATIVO por cliente por versão de template.
        Index(
            "uq_customer_cards_one_active",
            "customer_id",
            "template_version_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        Index("ix_customer_cards_tenant_id_status", "tenant_id", "status"),
        Index("ix_customer_cards_customer_id", "customer_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("customers.id", ondelete="CASCADE"), nullable=False
    )
    template_version_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("card_template_versions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[CustomerCardStatus] = mapped_column(
        pg_enum(CustomerCardStatus, "customer_card_status"),
        nullable=False,
        default=CustomerCardStatus.ACTIVE,
    )
    # Cache do saldo. A verdade é sum(stamp_events.delta) — este campo existe
    # só pra listagem rápida e é reescrito na mesma transação do carimbo.
    stamp_balance: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_stamped_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    events: Mapped[list["StampEvent"]] = relationship(back_populates="card")


class StampEvent(Base, UUIDPk):
    """
    Ledger append-only de carimbos. NUNCA sofre UPDATE/DELETE — há trigger no
    banco bloqueando (migration 0002). Estorno é um novo evento com delta = -1.
    """

    __tablename__ = "stamp_events"
    __table_args__ = (
        # Sequência por cartão: dois carimbos concorrentes colidem aqui e um
        # deles falha, em vez de os dois passarem.
        UniqueConstraint("card_id", "seq", name="uq_stamp_events_card_id_seq"),
        # Idempotência: retry do app/atendente não vira carimbo duplicado.
        UniqueConstraint(
            "tenant_id", "idempotency_key", name="uq_stamp_events_tenant_id_idempotency_key"
        ),
        CheckConstraint("delta <> 0", name="delta_not_zero"),
        Index("ix_stamp_events_tenant_id_created_at", "tenant_id", "created_at"),
    )

    card_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("customer_cards.id", ondelete="CASCADE"),
        nullable=False,
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    delta: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    source: Mapped[StampSource] = mapped_column(
        pg_enum(StampSource, "stamp_source"), nullable=False
    )
    staff_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    token_id: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("stamp_tokens.id", ondelete="SET NULL"), nullable=True
    )
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)
    # Contexto da operação: valor da compra, nº do cupom, IP, device.
    context: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )

    card: Mapped[CustomerCard] = relationship(back_populates="events")


class StampToken(Base, UUIDPk):
    """
    Token efêmero de uso único que autoriza UM carimbo.

    Guardamos só o hash: se o banco vazar, os QRs em circulação não viram
    carimbos. O valor em claro só existe no QR renderizado.
    """

    __tablename__ = "stamp_tokens"
    __table_args__ = (
        Index("ix_stamp_tokens_tenant_id_expires_at", "tenant_id", "expires_at"),
        CheckConstraint("expires_at > created_at", name="expiry_after_creation"),
    )

    # sha256 do token em claro, hex
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    mode: Mapped[TokenMode] = mapped_column(pg_enum(TokenMode, "token_mode"), nullable=False)
    # STORE_QR: quem gerou. CUSTOMER_QR: fica nulo até ser escaneado.
    issued_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # STORE_QR pode ser emitido antes de saber o cliente -> nullable.
    card_id: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("customer_cards.id", ondelete="CASCADE"), nullable=True
    )
    template_version_id: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("card_template_versions.id", ondelete="CASCADE"),
        nullable=True,
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # Consumo atômico: UPDATE ... WHERE consumed_at IS NULL.
    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    consumed_by_card_id: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("customer_cards.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )


class Redemption(Base, UUIDPk, Timestamps):
    """Resgate do prêmio quando o cartão fecha."""

    __tablename__ = "redemptions"
    __table_args__ = (
        UniqueConstraint("card_id", name="uq_redemptions_card_id"),
        Index("ix_redemptions_tenant_id_created_at", "tenant_id", "created_at"),
    )

    card_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("customer_cards.id", ondelete="CASCADE"),
        nullable=False,
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    reward_label: Mapped[str] = mapped_column(String(200), nullable=False)
    staff_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
