from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.customer import auth as customer_auth
from app.api.v1.customer import wallet as customer_wallet
from app.api.v1.merchant import assets as merchant_assets
from app.api.v1.merchant import auth as merchant_auth
from app.api.v1.merchant import stamping as merchant_stamping
from app.api.v1.merchant import templates as merchant_templates
from app.api.v1.public import assets as public_assets
from app.api.v1.public import enrollment as public_enrollment

api_router = APIRouter(prefix="/api/v1")

# Painel da loja: JWT com aud=merchant, escopo app.tenant_id
merchant = APIRouter(prefix="/merchant")
merchant.include_router(merchant_auth.router)
merchant.include_router(merchant_templates.router)
merchant.include_router(merchant_assets.router)
merchant.include_router(merchant_stamping.router)

# App do cliente: JWT com aud=customer, escopo app.customer_id
customer = APIRouter(prefix="/customer")
customer.include_router(customer_auth.router)
customer.include_router(customer_wallet.router)

api_router.include_router(merchant)
api_router.include_router(customer)
api_router.include_router(public_enrollment.router)
api_router.include_router(
    public_assets.router, prefix="/public"
)
