"""
Envio de OTP por SMS ou e-mail.

DESENHO

Um provedor é uma função `async (destino, codigo) -> None`. O serviço de OTP
não sabe qual está ativo — só chama `enviar()`, que escolhe pelo `.env`. Trocar
de provedor, ou usar SMS para telefone e e-mail para... e-mail, é configuração,
não mudança de código.

PROVEDORES INCLUÍDOS

- `log`: escreve no log. É o padrão em desenvolvimento; nunca use em produção
  (a guarda em `config.py` barra isso: `exigir_otp` liga sozinho em produção,
  e se `OTP_PROVIDER` continuar `log` lá, os códigos vão parar no log do
  servidor em vez de chegar a alguém — mantenha a guarda também cobrindo isto
  se decidir automatizar).
- `twilio`: SMS via Twilio. Precisa de `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`,
  `TWILIO_FROM_NUMBER`.
- `sendgrid`: e-mail via SendGrid. Precisa de `SENDGRID_API_KEY` e
  `SENDGRID_FROM_EMAIL`. Usado para destinos que são e-mail (reset de senha do
  painel); telefone sempre vai por SMS.

Adicionar um provedor novo: escreva a função, registre em `_PROVEDORES`, aponte
`OTP_PROVIDER` para o nome. Nenhum outro arquivo muda.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

from app.core.config import get_settings

logger = logging.getLogger("fidelidade.otp")
settings = get_settings()

Provedor = Callable[[str, str], Awaitable[None]]


def _eh_telefone(destino: str) -> bool:
    return destino.lstrip("+").isdigit() and destino.startswith("+")


# --------------------------------------------------------------------------
# Provedor: log (desenvolvimento)
# --------------------------------------------------------------------------
async def _via_log(destino: str, codigo: str) -> None:
    logger.info("[OTP] destino=%s codigo=%s (envio real nao configurado)", destino, codigo)
    print(f"[OTP] destino={destino} codigo={codigo}  (envio real nao configurado)")


# --------------------------------------------------------------------------
# Provedor: Twilio (SMS)
# --------------------------------------------------------------------------
async def _via_twilio(destino: str, codigo: str) -> None:
    """
    Requer: pip install twilio (não está no requirements.txt por padrão —
    só instale se for usar este provedor, para não pesar quem não precisa).
    """
    if not settings.twilio_account_sid or not settings.twilio_auth_token:
        raise RuntimeError(
            "OTP_PROVIDER=twilio mas TWILIO_ACCOUNT_SID/TWILIO_AUTH_TOKEN nao "
            "estao configurados."
        )
    try:
        from twilio.rest import Client
    except ImportError as exc:
        raise RuntimeError(
            "OTP_PROVIDER=twilio precisa do pacote twilio: pip install twilio"
        ) from exc

    import asyncio

    def _enviar_sync() -> None:
        cliente = Client(settings.twilio_account_sid, settings.twilio_auth_token)
        cliente.messages.create(
            to=destino,
            from_=settings.twilio_from_number,
            body=f"Seu codigo Fidelidade: {codigo}. Vale por 10 minutos.",
        )

    # A SDK da Twilio é síncrona; roda numa thread para não travar o event loop.
    await asyncio.to_thread(_enviar_sync)


# --------------------------------------------------------------------------
# Provedor: SendGrid (e-mail)
# --------------------------------------------------------------------------
async def _via_sendgrid(destino: str, codigo: str) -> None:
    """Requer: pip install sendgrid"""
    if not settings.sendgrid_api_key:
        raise RuntimeError("OTP_PROVIDER=sendgrid mas SENDGRID_API_KEY nao esta configurado.")
    try:
        from sendgrid import SendGridAPIClient
        from sendgrid.helpers.mail import Mail
    except ImportError as exc:
        raise RuntimeError(
            "OTP_PROVIDER=sendgrid precisa do pacote sendgrid: pip install sendgrid"
        ) from exc

    import asyncio

    mensagem = Mail(
        from_email=settings.sendgrid_from_email,
        to_emails=destino,
        subject="Seu código de verificação",
        plain_text_content=f"Seu código: {codigo}\n\nVale por 10 minutos.",
    )

    def _enviar_sync() -> None:
        SendGridAPIClient(settings.sendgrid_api_key).send(mensagem)

    await asyncio.to_thread(_enviar_sync)


# --------------------------------------------------------------------------
_PROVEDORES: dict[str, Provedor] = {
    "log": _via_log,
    "twilio": _via_twilio,
    "sendgrid": _via_sendgrid,
}


async def enviar(destino: str, codigo: str) -> None:
    """
    Ponto único de envio. Escolhe o provedor pelo destino quando o configurado
    for "auto": telefone via SMS, e-mail via e-mail.
    """
    nome = settings.otp_provider
    if nome == "auto":
        nome = "twilio" if _eh_telefone(destino) else "sendgrid"

    provedor = _PROVEDORES.get(nome)
    if provedor is None:
        raise RuntimeError(
            f"OTP_PROVIDER={nome!r} desconhecido. Opcoes: {', '.join(_PROVEDORES)}, auto."
        )
    await provedor(destino, codigo)
