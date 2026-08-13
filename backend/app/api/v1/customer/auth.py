from __future__ import annotations

from fastapi import APIRouter, Request

from app.api.deps import PublicSessionDep
from app.core.rate_limit import ip_do_pedido, sucesso, verificar
from app.core.config import get_settings
from app.core.exceptions import BadRequest
from app.schemas.api import (
    CustomerAuthRequest,
    SolicitarOtpOut,
    SolicitarOtpRequest,
    TokenResponse,
)
from app.services import otp as otp_service
from app.services import auth as auth_service

settings = get_settings()

router = APIRouter(prefix="/auth", tags=["customer:auth"])


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: CustomerAuthRequest, session: PublicSessionDep, request: Request
) -> TokenResponse:
    """
    Cria a conta do cliente se ainda nao existir.

    PENDENTE PARA PRODUCAO: exigir OTP verificado antes de emitir o token.
    Hoje, quem souber o telefone de alguem entra na conta dessa pessoa.
    """
    # Sem senha, o telefone e a unica coisa entre um estranho e a carteira de
    # alguem. O limite e o que impede varrer faixas de numero descobrindo
    # quem e cliente de qual loja — ate o OTP entrar.
    chave = f"{ip_do_pedido(request)}|{payload.phone_e164 or payload.email or ''}"
    verificar("login_cliente", chave)

    resposta = await auth_service.authenticate_customer(
        session,
        phone_e164=payload.phone_e164,
        email=payload.email,
        display_name=payload.display_name,
        codigo=payload.codigo,
    )
    sucesso("login_cliente", chave)
    return resposta


@router.post("/otp", response_model=SolicitarOtpOut)
async def solicitar_codigo(
    payload: SolicitarOtpRequest, session: PublicSessionDep, request: Request
) -> SolicitarOtpOut:
    """
    Envia o codigo de verificacao.

    Responde igual para numero conhecido e desconhecido: dizer se ja existe
    conta entregaria, a quem tem so o numero, quem e cliente da plataforma.
    """
    destino = payload.phone_e164 or (payload.email or "").lower()
    if not destino:
        raise BadRequest("informe telefone ou email", code="missing_identifier")

    verificar("login_cliente", f"{ip_do_pedido(request)}|{destino}")

    codigo = await otp_service.solicitar(session, destino)
    return SolicitarOtpOut(
        enviado=True,
        validade_segundos=otp_service.VALIDADE_SEGUNDOS,
        codigo_de_teste=codigo,
    )
