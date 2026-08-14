"""
Recuperação de senha do painel.

Reaproveita `otp_codes` e a lógica de `app/services/otp.py` — mesmo problema
(provar que a pessoa controla um canal), mesma solução. A única diferença é o
`destino`: aqui é sempre um e-mail de conta existente, então prefixamos com
`reset:` para um código de reset nunca ser aceito como login de cliente, e
vice-versa, mesmo que by acaso o mesmo texto apareça nos dois.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequest
from app.core.password_policy import avaliar
from app.core.security import hash_password
from app.models.identity import User
from app.services import otp as otp_service

PREFIXO = "reset:"


async def solicitar(session: AsyncSession, email: str) -> str | None:
    """
    Gera e envia o código de reset.

    Sempre responde como se o e-mail existisse — dizer que não existe
    entregaria, a quem só tem um e-mail, se aquela loja tem conta na
    plataforma. A diferença fica invisível para quem pergunta.
    """
    email = email.strip().lower()
    usuario = await session.scalar(select(User).where(User.email == email))
    if usuario is None or not usuario.is_active:
        # Ainda chama solicitar(), para o tempo de resposta não vazar a
        # diferença entre "existe" e "não existe" por timing.
        destino_falso = f"{PREFIXO}inexistente:{email}"
        await otp_service.solicitar(session, destino_falso)
        return None

    return await otp_service.solicitar(session, f"{PREFIXO}{email}")


async def redefinir(session: AsyncSession, email: str, codigo: str, nova_senha: str) -> None:
    """Verifica o código e troca a senha. Levanta BadRequest se algo falhar."""
    email = email.strip().lower()

    usuario = await session.scalar(select(User).where(User.email == email))
    if usuario is None:
        # Mesma mensagem genérica do código errado — não diferencia.
        raise BadRequest("Código inválido ou expirado.", code="otp_invalido")

    await otp_service.verificar(session, f"{PREFIXO}{email}", codigo)

    resultado = avaliar(nova_senha, {"email": email})
    if not resultado.valida:
        raise BadRequest(" ".join(resultado.erros), code="senha_fraca")

    usuario.password_hash = hash_password(nova_senha)
    await session.flush()
