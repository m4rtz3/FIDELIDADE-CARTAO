from __future__ import annotations

from fastapi import APIRouter, Request

from app.api.deps import PublicSessionDep
from app.core.rate_limit import ip_do_pedido, verificar
from app.services import cards as cards_service

router = APIRouter(prefix="/public", tags=["public"])


@router.get("/enrollment/{code}")
async def preview_enrollment(
    code: str, session: PublicSessionDep, request: Request
) -> dict:
    """
    Preview do cartao ANTES do login.

    Quem escaneia o QR do balcao cai aqui: ve como e o cartao e o que ganha,
    e so entao decide criar conta. Exigir login antes de mostrar o que e mata
    a conversao.
    """
    # Rota publica e sem auth: o limite impede varrer codigos de adesao para
    # mapear quais lojas existem na plataforma.
    verificar("adesao", ip_do_pedido(request))

    version, tenant = await cards_service.resolve_enrollment_code(session, code)
    return {
        "enrollment_code": version.enrollment_code,
        "tenant_name": tenant.trade_name,
        "reward_label": version.reward_label,
        "stamp_goal": version.stamp_goal,
        "design": version.design,
        "terms": version.rules.get("terms"),
    }
