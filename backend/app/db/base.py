from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, MetaData, func
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Convenção de nomes: garante que o Alembic gere nomes determinísticos
# para constraints/índices (sem isso, autogenerate quebra em downgrade).
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)

    # eager_defaults: colunas com default/onupdate no banco (created_at,
    # updated_at, id) voltam via RETURNING no proprio INSERT/UPDATE. Sem isso
    # elas ficam expiradas apos o flush e qualquer leitura dispara IO lazy —
    # que em contexto async explode com MissingGreenlet.
    __mapper_args__ = {"eager_defaults": True}


class UUIDPk:
    """PK UUID gerada no banco (gen_random_uuid, nativo do PG 13+)."""

    id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    )


class Timestamps:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
