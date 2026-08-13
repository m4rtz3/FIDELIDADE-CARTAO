from __future__ import annotations

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Index, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPk


class OtpCode(Base, UUIDPk):
    """
    Codigo de verificacao do login do cliente.

    Sem FK para customers de proposito: o codigo e emitido ANTES de saber se a
    pessoa ja tem conta — e descobrir isso e justamente o que nao queremos
    revelar a quem so tem o numero.
    """

    __tablename__ = "otp_codes"
    __table_args__ = (
        Index("ix_otp_codes_destino_created", "destino", "created_at"),
        CheckConstraint("expires_at > created_at", name="expiry_after_creation"),
    )

    destino: Mapped[str] = mapped_column(String(255), nullable=False)
    # Guardamos o hash: se o banco vazar, os codigos em transito nao viram sessoes.
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    tentativas: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )
