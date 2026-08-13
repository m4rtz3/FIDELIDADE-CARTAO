from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import jwt
from argon2 import PasswordHasher


from app.core.config import get_settings

settings = get_settings()
_hasher = PasswordHasher()

Audience = Literal["merchant", "customer"]


# --------------------------------------------------------------------------
# Senhas
# --------------------------------------------------------------------------
def hash_password(plain: str) -> str:
    return _hasher.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    try:
        _hasher.verify(hashed, plain)
        return True
    except Exception:
        return False


def needs_rehash(hashed: str) -> bool:
    try:
        return _hasher.check_needs_rehash(hashed)
    except Exception:
        return False


# --------------------------------------------------------------------------
# JWT
# --------------------------------------------------------------------------
def create_access_token(
    subject: uuid.UUID,
    audience: Audience,
    extra: dict[str, Any] | None = None,
    ttl_minutes: int | None = None,
) -> str:
    now = datetime.now(UTC)
    ttl = ttl_minutes or settings.access_token_ttl_minutes
    payload: dict[str, Any] = {
        "sub": str(subject),
        "aud": audience,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=ttl)).timestamp()),
        "jti": secrets.token_urlsafe(12),
    }
    payload.update(extra or {})
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str, audience: Audience) -> dict[str, Any]:
    """Levanta jwt.PyJWTError se inválido/expirado/audiência errada."""
    return jwt.decode(
        token,
        settings.jwt_secret,
        algorithms=[settings.jwt_algorithm],
        audience=audience,
    )


# --------------------------------------------------------------------------
# Token de carimbo (modo STORE_QR)
# --------------------------------------------------------------------------
# Alfabeto sem I/O/0/1: sao os caracteres que a pessoa erra ao digitar.
_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
def new_stamp_token() -> tuple[str, str]:
    """
    Retorna (valor_em_claro, sha256_hex).

    O valor em claro só existe no QR renderizado; o banco guarda o hash. Se o
    banco vazar, os QRs em circulação não viram carimbos.

    O token é CURTO de propósito: 10 caracteres de um alfabeto de 32 (sem
    I/O/0/1, que se confundem). Isso dá 32^10 ≈ 10^15 combinações — muito além
    do que dá para adivinhar em 120 segundos de validade, com uso único e
    escopo de uma loja — e cabe na tela para o cliente digitar quando escanear
    não for prático. Um token_urlsafe(32) seria mais forte na teoria e
    impossível de digitar na prática.
    """
    plain = "".join(secrets.choice(_ALPHABET) for _ in range(10))
    return plain, hash_stamp_token(plain)


def normalizar_token(token: str) -> str:
    """
    Devolve o token como ele foi gravado.

    O codigo aparece na tela formatado (`37MJM-FQGS4`) para ser lido e digitado
    em voz alta, mas o hash guardado e do valor SEM hifen. Sem normalizar, o
    cliente digita exatamente o que ve e recebe "QR invalido" — que foi o que
    aconteceu.

    Tambem tolera espacos e caixa baixa, que aparecem quando a pessoa digita a
    mao ou o celular "ajuda" com autocorrecao.
    """
    return (token or "").strip().replace("-", "").replace(" ", "").upper()


def formatar_token(token: str) -> str:
    """ABCDE-FGHIJ — mais fácil de ler e digitar em voz alta."""
    return f"{token[:5]}-{token[5:]}" if len(token) == 10 else token


def hash_stamp_token(plain: str) -> str:
    return hashlib.sha256(plain.encode()).hexdigest()


# --------------------------------------------------------------------------
# Código rotativo (modo CUSTOMER_QR) — TOTP sobre HMAC-SHA256
# --------------------------------------------------------------------------
def new_rotating_secret() -> bytes:
    return secrets.token_bytes(32)


def _counter(period: int, at: float | None = None) -> int:
    return int((at if at is not None else time.time()) // period)


def rotating_code(
    secret: bytes, card_id: uuid.UUID, at: float | None = None, digits: int = 8
) -> str:
    """
    Código de 8 dígitos que muda a cada `customer_qr_period_seconds`.

    Amarrado ao cartão: um código do cartão A não carimba o cartão B, mesmo
    sendo do mesmo cliente e do mesmo instante.
    """
    period = settings.customer_qr_period_seconds
    msg = f"{card_id}:{_counter(period, at)}".encode()
    digest = hmac.new(secret, msg, hashlib.sha256).digest()
    offset = digest[-1] & 0x0F
    code = int.from_bytes(digest[offset : offset + 4], "big") & 0x7FFFFFFF
    return str(code % (10**digits)).zfill(digits)


def verify_rotating_code(
    secret: bytes, card_id: uuid.UUID, code: str, window: int = 1
) -> bool:
    """
    Aceita a janela atual e `window` janelas para trás/frente — cobre relógio
    do celular fora de sincronia e o tempo entre exibir e escanear.
    """
    period = settings.customer_qr_period_seconds
    now = time.time()
    for step in range(-window, window + 1):
        expected = rotating_code(secret, card_id, at=now + step * period)
        if hmac.compare_digest(expected, code.strip()):
            return True
    return False


def encode_customer_qr(card_id: uuid.UUID, code: str) -> str:
    """Payload do QR do cliente: identifica o cartão e carrega o código."""
    raw = f"{card_id}|{code}".encode()
    return "FC1." + base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_customer_qr(payload: str) -> tuple[uuid.UUID, str]:
    if not payload.startswith("FC1."):
        raise ValueError("payload de QR desconhecido")
    body = payload[4:]
    body += "=" * (-len(body) % 4)
    card_str, _, code = base64.urlsafe_b64decode(body).decode().partition("|")
    return uuid.UUID(card_str), code


# --------------------------------------------------------------------------
# Códigos públicos
# --------------------------------------------------------------------------
def new_enrollment_code(length: int = 10) -> str:
    return "".join(secrets.choice(_ALPHABET) for _ in range(length))


def new_idempotency_key() -> str:
    return secrets.token_hex(16)