from __future__ import annotations

import uuid

from fastapi import APIRouter, Request
from sqlalchemy import select

from app.api.deps import MerchantDep, PublicSessionDep, SessionDep
from app.core.cnpj import CnpjInvalido, formatar as formatar_cnpj
from app.core.cnpj import validar as validar_cnpj
from app.core.exceptions import BadRequest
from app.core.password_policy import avaliar as avaliar_senha
from app.core.rate_limit import ip_do_pedido, sucesso, verificar
from app.models.identity import Tenant
from app.schemas.api import (
    ChecagemSenhaOut,
    ChecagemSenhaRequest,
    ConsultaCnpjOut,
    LoginRequest,
    SignupRequest,
    TokenResponse,
)
from app.services import auth as auth_service
from app.services import cnpj_lookup

router = APIRouter(prefix="/auth", tags=["merchant:auth"])


@router.post("/signup", response_model=TokenResponse, status_code=201)
async def signup(
    payload: SignupRequest, session: PublicSessionDep, request: Request
) -> TokenResponse:
    # Limite por IP: cadastro cria loja e consulta a Receita, entao e um alvo
    # tanto de spam quanto de abuso da cota da API externa.
    verificar("cadastro", ip_do_pedido(request))
    user, tenant = await auth_service.signup_merchant(
        session,
        email=payload.email,
        full_name=payload.full_name,
        password=payload.password,
        cnpj=payload.cnpj,
        legal_name=payload.legal_name,
        trade_name=payload.trade_name,
    )
    return await auth_service.login_merchant(
        session, email=payload.email, password=payload.password, tenant_id=tenant.id
    )


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest, session: PublicSessionDep, request: Request
) -> TokenResponse:
    """
    Sem tenant_id e com mais de uma loja, devolve 200 com access_token vazio e
    available_tenants preenchido — o front mostra o seletor e reenvia.
    """
    # A chave junta IP e e-mail: so o IP deixaria um escritorio inteiro dividir
    # o mesmo limite, e so o e-mail deixaria um atacante variar o alvo para
    # escapar. Os dois juntos limitam a forca bruta sem prender quem trabalha.
    chave = f"{ip_do_pedido(request)}|{payload.email.lower()}"
    verificar("login_painel", chave)

    resposta = await auth_service.login_merchant(
        session, email=payload.email, password=payload.password, tenant_id=payload.tenant_id
    )
    sucesso("login_painel", chave)
    return resposta


@router.post("/switch-tenant/{tenant_id}", response_model=TokenResponse)
async def switch_tenant(
    tenant_id: uuid.UUID, principal: MerchantDep, session: SessionDep
) -> TokenResponse:
    return await auth_service.switch_tenant(
        session, user_id=principal.user_id, tenant_id=tenant_id
    )


@router.get("/cnpj/{cnpj}", response_model=ConsultaCnpjOut)
async def consultar_cnpj(
    cnpj: str, session: PublicSessionDep, request: Request
) -> ConsultaCnpjOut:
    """
    Consulta usada pelo formulario enquanto a pessoa digita.

    Devolve a razao social para preencher o campo sozinho — digitar a razao
    social a mao e fonte garantida de divergencia com a Receita.
    """
    verificar("consulta_cnpj", ip_do_pedido(request))

    try:
        limpo = validar_cnpj(cnpj)
    except CnpjInvalido as exc:
        raise BadRequest(str(exc), code="cnpj_invalido") from None

    resultado = await cnpj_lookup.consultar(limpo)

    # Ja existe loja com este CNPJ? Melhor avisar agora do que no submit.
    ja_existe = await session.scalar(select(Tenant.id).where(Tenant.cnpj == limpo))

    return ConsultaCnpjOut(
        cnpj=limpo,
        cnpj_formatado=formatar_cnpj(limpo),
        status=resultado.status.value,
        valido=not resultado.bloqueia_cadastro,
        disponivel=ja_existe is None,
        razao_social=resultado.razao_social,
        nome_fantasia=resultado.nome_fantasia,
        situacao=resultado.situacao.value,
        municipio=resultado.municipio,
        uf=resultado.uf,
        mensagem=(
            "Ja existe uma loja cadastrada com este CNPJ."
            if ja_existe is not None
            else resultado.mensagem
        ),
    )


@router.post("/check-password", response_model=ChecagemSenhaOut)
async def checar_senha(payload: ChecagemSenhaRequest) -> ChecagemSenhaOut:
    """
    Avalia a senha sem cadastrar nada.

    A mesma funcao roda no submit — esta rota existe so para a tela mostrar a
    checklist ao vivo, nunca como unica barreira.
    """
    resultado = avaliar_senha(
        payload.password,
        {
            "email": payload.email,
            "loja": payload.trade_name,
            "cnpj": payload.cnpj,
        },
    )
    return ChecagemSenhaOut(
        valida=resultado.valida,
        forca=resultado.forca,
        requisitos=resultado.requisitos,
        erros=resultado.erros,
    )
