from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import get_settings

settings = get_settings()

@asynccontextmanager
async def ciclo_de_vida(app: FastAPI):
    """
    Recusa subir em producao com configuracao insegura.

    Derrubar no boot e barulhento de proposito: a alternativa e a aplicacao
    subir sem parecer que ha algo errado e so descobrirmos depois.
    """
    problemas = settings.validar_para_producao() if settings.em_producao else []
    if problemas:
        raise RuntimeError(
            "Configuracao insegura para producao:\n  - " + "\n  - ".join(problemas)
        )
    yield


app = FastAPI(
    lifespan=ciclo_de_vida,
    title="Cartao Fidelidade API",
    version="0.1.0",
    description=(
        "Plataforma multi-tenant de cartao fidelidade digital. "
        "Isolamento entre lojas garantido por Row Level Security no Postgres."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.middleware("http")
async def cabecalhos_de_seguranca(request: Request, call_next):
    """
    Cabecalhos aplicados a TODA resposta.

    Nenhum deles substitui as validacoes do servidor — sao a camada que reduz
    o estrago quando algo escapa. O CSP daqui e propositalmente restritivo:
    a API so devolve JSON, entao nao precisa carregar nada.
    """
    resposta = await call_next(request)
    resposta.headers.setdefault("X-Content-Type-Options", "nosniff")
    resposta.headers.setdefault("X-Frame-Options", "DENY")
    resposta.headers.setdefault("Referrer-Policy", "no-referrer")
    resposta.headers.setdefault(
        "Permissions-Policy", "geolocation=(), microphone=(), payment=()"
    )
    resposta.headers.setdefault(
        "Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"
    )
    if settings.em_producao:
        # So em producao: em desenvolvimento isto forcaria HTTPS no localhost
        # e o navegador guardaria isso por meses.
        resposta.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    return resposta


app.include_router(api_router)


@app.get("/health", tags=["infra"])
async def health() -> dict:
    return {"status": "ok", "environment": settings.environment}
