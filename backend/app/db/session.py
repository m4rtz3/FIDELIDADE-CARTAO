from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings

settings = get_settings()

engine = create_async_engine(
    settings.database_url,
    echo=settings.db_echo,
    pool_size=settings.db_pool_size,
    max_overflow=settings.db_max_overflow,
    pool_pre_ping=True,
)

SessionLocal = async_sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
)


async def set_tenant_scope(session: AsyncSession, tenant_id: uuid.UUID | None) -> None:
    """
    Define o tenant corrente da transação. As policies de RLS leem
    `app.tenant_id`, então toda query passa a ser filtrada pelo Postgres —
    mesmo que alguém esqueça o WHERE no repositório.

    is_local=true: o valor morre no fim da transação e não vaza para a próxima
    requisição que pegar a mesma conexão do pool.
    """
    await session.execute(
        text("SELECT set_config('app.tenant_id', :tid, true)"),
        {"tid": str(tenant_id) if tenant_id else ""},
    )


async def set_customer_scope(session: AsyncSession, customer_id: uuid.UUID | None) -> None:
    """Define o cliente final corrente da transacao (policies do app do cliente)."""
    await session.execute(
        text("SELECT set_config('app.customer_id', :cid, true)"),
        {"cid": str(customer_id) if customer_id else ""},
    )


async def clear_scope(session: AsyncSession) -> None:
    """Zera os dois escopos. Use antes de operacoes de cadastro/login."""
    await session.execute(
        text(
            "SELECT set_config('app.tenant_id', '', true), "
            "       set_config('app.customer_id', '', true)"
        )
    )


@asynccontextmanager
async def tenant_session(tenant_id: uuid.UUID) -> AsyncIterator[AsyncSession]:
    """Sessão já escopada num tenant. Use em jobs e scripts."""
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant_scope(session, tenant_id)
            yield session


async def get_session() -> AsyncIterator[AsyncSession]:
    """Dependency do FastAPI (sem escopo — o middleware de auth aplica)."""
    async with SessionLocal() as session:
        yield session
