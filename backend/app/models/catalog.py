from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Timestamps, UUIDPk
from app.models.enums import StampMode, TemplateVersionStatus, pg_enum


class CardTemplate(Base, UUIDPk, Timestamps):
    """
    Um "cartão" do ponto de vista da loja (ex: "Cartão do Café").
    O conteúdo real mora nas versões — assim dá pra ter rascunho e histórico
    sem quebrar os cartões que os clientes já pegaram.
    """

    __tablename__ = "card_templates"
    __table_args__ = (Index("ix_card_templates_tenant_id_archived", "tenant_id", "archived"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    # lazy="selectin": em async, acesso lazy levanta MissingGreenlet. Carregar
    # junto e o comportamento seguro por padrao aqui — um template tem poucas
    # versoes, entao o custo e irrelevante.
    versions: Mapped[list["CardTemplateVersion"]] = relationship(
        back_populates="template",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="CardTemplateVersion.version_no",
    )


class CardTemplateVersion(Base, UUIDPk, Timestamps):
    """
    Uma versão do cartão. DRAFT é editável; PUBLISHED é imutável.

    Imutabilidade importa: se a loja mudar "10 selos" para "15 selos" depois,
    quem já tem cartão continua na regra que aceitou. Nova regra = nova versão.
    """

    __tablename__ = "card_template_versions"
    __table_args__ = (
        UniqueConstraint(
            "template_id", "version_no", name="uq_card_template_versions_template_id_version_no"
        ),
        # Só UMA versão publicada por template, garantido no banco.
        Index(
            "uq_card_template_versions_one_published",
            "template_id",
            unique=True,
            postgresql_where=text("status = 'published'"),
        ),
        Index("ix_card_template_versions_tenant_id_status", "tenant_id", "status"),
        CheckConstraint("stamp_goal BETWEEN 1 AND 100", name="stamp_goal_range"),
        CheckConstraint(
            "enrollment_code IS NOT NULL OR status <> 'published'",
            name="published_needs_enrollment_code",
        ),
    )

    template_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("card_templates.id", ondelete="CASCADE"),
        nullable=False,
    )
    # Denormalizado de propósito: permite RLS e filtro sem JOIN em toda query.
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[TemplateVersionStatus] = mapped_column(
        pg_enum(TemplateVersionStatus, "template_version_status"),
        nullable=False,
        default=TemplateVersionStatus.DRAFT,
    )

    # --- Editor (Canvas) ---
    # JSON declarativo próprio: {canvas:{w,h,bg}, layers:[...], stampSlot:{...}}
    # Renderizado igual no editor, no app do cliente e no preview/PDF.
    design: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )

    # --- Regras ---
    stamp_goal: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    stamp_mode: Mapped[StampMode] = mapped_column(
        pg_enum(StampMode, "stamp_mode"), nullable=False, default=StampMode.BOTH
    )
    # Anti-abuso: intervalo mínimo entre dois carimbos do mesmo cliente.
    stamp_cooldown_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1800
    )
    max_stamps_per_day: Mapped[int | None] = mapped_column(Integer, nullable=True)
    card_validity_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reward_label: Mapped[str] = mapped_column(String(200), nullable=False)
    # Regras extras variáveis: valor mínimo por compra, mensagem/valor por
    # quadrado, bônus, restrição de horário. Fica em JSON pra não virar
    # 40 colunas nullable.
    rules: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )

    # Código público do QR de adesão (só identifica a versão; não é segredo).
    enrollment_code: Mapped[str | None] = mapped_column(
        String(24), nullable=True, unique=True
    )
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    published_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    template: Mapped[CardTemplate] = relationship(back_populates="versions")
