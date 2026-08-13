from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, text
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPk


class Asset(Base, UUIDPk):
    """
    Imagem enviada por uma loja para usar no cartao.

    O arquivo em si fica no disco (ou bucket); aqui vive so o metadado. O
    conteudo e servido por rota publica sem auth — a imagem esta impressa num
    cartao fidelidade, entao e publica por natureza. O que e tenant-scoped e
    quem pode CRIAR e LISTAR.
    """

    __tablename__ = "assets"
    __table_args__ = (
        Index("ix_assets_tenant_id_created_at", "tenant_id", "created_at"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    # Nome no disco: <id>.<ext>. Guardado explicitamente para nao depender de
    # derivar extensao a partir do content_type na hora de servir.
    storage_name: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    original_name: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(60), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    uploaded_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )
