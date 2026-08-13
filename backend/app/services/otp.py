"""
Verificação em duas etapas para o login do cliente.

O PROBLEMA QUE ISTO RESOLVE

O login do cliente é só telefone, sem senha — decisão de produto correta, porque
exigir cadastro longo mata a adesão no balcão. Mas sem verificação, saber o
telefone de alguém dava acesso à carteira dessa pessoa. Bastava digitar um
número.

Agora o telefone só abre a conta se a pessoa provar que o recebe.

O QUE FALTA PARA PRODUÇÃO

O envio está desligado: em desenvolvimento o código aparece na resposta da API
para você conseguir testar. Antes de ir ao ar, ligue um provedor de SMS/e-mail
em `_enviar()` e o código para de ser devolvido — a própria função recusa
devolvê-lo quando `ENVIRONMENT=production`.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import BadRequest, TooManyRequests
from app.models.otp import OtpCode

settings = get_settings()

VALIDADE_SEGUNDOS = 600          # 10 minutos: tempo de sobra para um SMS chegar
MAX_TENTATIVAS = 5               # errou 5 vezes, o código morre
TAMANHO = 6
INTERVALO_MINIMO_SEGUNDOS = 60   # entre dois pedidos para o mesmo destino


def _hash(codigo: str) -> str:
    return hashlib.sha256(codigo.encode()).hexdigest()


def _novo_codigo() -> str:
    """
    6 dígitos com gerador criptográfico.

    `secrets` e não `random`: o segundo é previsível a partir de algumas
    saídas, o que aqui significaria prever o código de outra pessoa.
    """
    return f"{secrets.randbelow(10**TAMANHO):0{TAMANHO}d}"


async def solicitar(session: AsyncSession, destino: str) -> str | None:
    """
    Gera e "envia" um código. Devolve o código apenas fora de produção.

    Não diz se o destino já tem conta — isso vazaria quem é cliente da
    plataforma para quem sabe apenas o número.
    """
    agora = datetime.now(UTC)

    # Impede usar o sistema para mandar SMS de graça para terceiros.
    ultimo = await session.scalar(
        select(OtpCode)
        .where(OtpCode.destino == destino)
        .order_by(OtpCode.created_at.desc())
        .limit(1)
    )
    if ultimo and (agora - ultimo.created_at).total_seconds() < INTERVALO_MINIMO_SEGUNDOS:
        espera = INTERVALO_MINIMO_SEGUNDOS - int((agora - ultimo.created_at).total_seconds())
        raise TooManyRequests(
            f"Aguarde {espera}s para pedir outro código.", code="otp_muito_cedo"
        )

    # Códigos anteriores do mesmo destino deixam de valer: sem isso, cada
    # pedido aumentaria o número de códigos válidos ao mesmo tempo.
    await session.execute(
        update(OtpCode)
        .where(OtpCode.destino == destino, OtpCode.consumed_at.is_(None))
        .values(consumed_at=agora)
    )

    codigo = _novo_codigo()
    session.add(
        OtpCode(
            destino=destino,
            code_hash=_hash(codigo),
            expires_at=agora + timedelta(seconds=VALIDADE_SEGUNDOS),
        )
    )
    await session.flush()

    await _enviar(destino, codigo)

    # Em produção o código NUNCA volta na resposta — sairia do canal seguro e
    # a verificação perderia o sentido.
    return None if settings.em_producao else codigo


async def _enviar(destino: str, codigo: str) -> None:
    """
    Ponto de integração com SMS/e-mail.

    Deixado vazio de propósito: escolher o provedor é decisão de operação
    (Twilio, Zenvia, AWS SNS, SendGrid...). Enquanto não houver um, o código
    volta na resposta em desenvolvimento e a guarda de produção impede subir
    assim sem perceber.
    """
    print(f"[OTP] destino={destino} codigo={codigo}  (envio real nao configurado)")


async def verificar(session: AsyncSession, destino: str, codigo: str) -> None:
    """
    Consome o código. Levanta BadRequest se não conferir.

    Levanta a MESMA mensagem para código errado, expirado e inexistente: dizer
    qual dos três é entrega informação a quem está tentando adivinhar.
    """
    agora = datetime.now(UTC)
    codigo = (codigo or "").strip().replace(" ", "").replace("-", "")

    registro = await session.scalar(
        select(OtpCode)
        .where(OtpCode.destino == destino, OtpCode.consumed_at.is_(None))
        .order_by(OtpCode.created_at.desc())
        .limit(1)
    )

    generico = BadRequest("Código inválido ou expirado.", code="otp_invalido")

    if registro is None or registro.expires_at <= agora:
        raise generico

    if registro.tentativas >= MAX_TENTATIVAS:
        # Queima o código: sem isto, o atacante teria tentativas infinitas
        # pedindo um código novo e voltando a este.
        registro.consumed_at = agora
        await session.flush()
        raise generico

    # compare_digest: comparação de tempo constante. Comparar hashes com `==`
    # vaza, pelo tempo de resposta, quantos caracteres iniciais bateram.
    if not hmac.compare_digest(registro.code_hash, _hash(codigo)):
        registro.tentativas += 1
        await session.flush()
        raise generico

    registro.consumed_at = agora
    await session.flush()


async def limpar_expirados(session: AsyncSession) -> int:
    """Higiene: remove códigos velhos. Use num job diário."""
    from sqlalchemy import delete

    limite = datetime.now(UTC) - timedelta(days=1)
    resultado = await session.execute(delete(OtpCode).where(OtpCode.created_at < limite))
    return resultado.rowcount or 0
