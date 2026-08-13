from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)

from app.models.enums import (
    CustomerCardStatus,
    MembershipRole,
    StampMode,
    StampSource,
    TemplateVersionStatus,
)
from app.core.cnpj import CnpjInvalido, validar as validar_cnpj
from app.core.password_policy import avaliar as avaliar_senha
from app.schemas.design import CardDesign


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


# ==========================================================================
# Auth — painel da loja
# ==========================================================================
class SignupRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=160)
    password: str = Field(max_length=128)
    cnpj: str = Field(min_length=14, max_length=18)
    legal_name: str = Field(min_length=2, max_length=200)
    trade_name: str = Field(min_length=2, max_length=120)

    @field_validator("cnpj")
    @classmethod
    def _cnpj_valido(cls, v: str) -> str:
        """Digitos verificadores. A existencia na Receita e checada no service."""
        try:
            return validar_cnpj(v)
        except CnpjInvalido as exc:
            raise ValueError(str(exc)) from None

    @model_validator(mode="after")
    def _senha_forte(self) -> "SignupRequest":
        """
        Roda depois dos outros campos porque precisa deles: a senha nao pode
        conter o e-mail, o nome da loja nem o CNPJ.
        """
        resultado = avaliar_senha(
            self.password,
            {
                "email": self.email,
                "loja": self.trade_name,
                "razao": self.legal_name,
                "nome": self.full_name,
                "cnpj": self.cnpj,
            },
        )
        if not resultado.valida:
            raise ValueError(" ".join(resultado.erros))
        return self


class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    tenant_id: uuid.UUID | None = None  # obrigatório se a pessoa tem N lojas


class TenantSummary(ORMModel):
    id: uuid.UUID
    trade_name: str
    slug: str
    role: MembershipRole | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    tenant: TenantSummary | None = None
    available_tenants: list[TenantSummary] = Field(default_factory=list)


class MeResponse(ORMModel):
    id: uuid.UUID
    email: str
    full_name: str
    tenant: TenantSummary
    role: MembershipRole


# ==========================================================================
# Templates e versões
# ==========================================================================
class CardRules(BaseModel):
    """Regras livres, fora das colunas indexadas."""

    model_config = ConfigDict(extra="forbid")

    min_purchase_cents: int | None = Field(default=None, ge=0)
    stamps_per_purchase: int = Field(default=1, ge=1, le=10)
    allow_multiple_cards: bool = False
    terms: str | None = Field(default=None, max_length=2000)
    # {"3": "Cafe pequeno gratis"} — brindes intermediários
    milestones: dict[str, str] = Field(default_factory=dict)


class TemplateCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=500)


class VersionUpdate(BaseModel):
    """Salvar rascunho. Tudo opcional: o editor faz autosave parcial."""

    design: CardDesign | None = None
    stamp_goal: int | None = Field(default=None, ge=1, le=100)
    stamp_mode: StampMode | None = None
    stamp_cooldown_seconds: int | None = Field(default=None, ge=0, le=86400)
    max_stamps_per_day: int | None = Field(default=None, ge=1, le=50)
    card_validity_days: int | None = Field(default=None, ge=1, le=3650)
    reward_label: str | None = Field(default=None, min_length=2, max_length=200)
    rules: CardRules | None = None


class VersionOut(ORMModel):
    id: uuid.UUID
    template_id: uuid.UUID
    version_no: int
    status: TemplateVersionStatus
    design: dict[str, Any]
    stamp_goal: int
    stamp_mode: StampMode
    stamp_cooldown_seconds: int
    max_stamps_per_day: int | None
    card_validity_days: int | None
    reward_label: str
    rules: dict[str, Any]
    enrollment_code: str | None
    published_at: datetime | None
    updated_at: datetime


class TemplateOut(ORMModel):
    id: uuid.UUID
    name: str
    description: str | None
    archived: bool
    created_at: datetime
    versions: list[VersionOut] = Field(default_factory=list)


class EnrollmentQrOut(BaseModel):
    enrollment_code: str
    enrollment_url: str
    qr_svg: str


# ==========================================================================
# Carimbo
# ==========================================================================
class StampTokenRequest(BaseModel):
    """Loja gera QR (modo STORE_QR). card_id opcional: pode emitir antes de
    saber quem é o cliente."""

    card_id: uuid.UUID | None = None
    template_version_id: uuid.UUID | None = None


class StampTokenOut(BaseModel):
    token: str
    codigo: str          # mesmo token, formatado para ler e digitar
    url: str
    qr_svg: str
    expires_at: datetime
    expires_in_seconds: int


class ScanRequest(BaseModel):
    """Loja escaneia o QR rotativo do cliente (modo CUSTOMER_QR)."""

    payload: str = Field(min_length=8, max_length=512)
    idempotency_key: str | None = Field(default=None, max_length=64)
    purchase_cents: int | None = Field(default=None, ge=0)


class RedeemStampRequest(BaseModel):
    """Cliente consome o token que a loja gerou (modo STORE_QR)."""

    token: str = Field(min_length=8, max_length=256)
    idempotency_key: str | None = Field(default=None, max_length=64)


class StampResult(BaseModel):
    card_id: uuid.UUID
    stamp_balance: int
    stamp_goal: int
    status: CustomerCardStatus
    completed: bool
    reward_label: str
    source: StampSource
    already_applied: bool = False


# ==========================================================================
# App do cliente
# ==========================================================================
class CustomerAuthRequest(BaseModel):
    phone_e164: str | None = Field(default=None, max_length=20)
    email: EmailStr | None = None
    display_name: str | None = Field(default=None, max_length=120)
    # Obrigatorio quando o OTP esta ligado (sempre, em producao).
    codigo: str | None = Field(default=None, max_length=12)

    @field_validator("phone_e164")
    @classmethod
    def _e164(cls, v: str | None) -> str | None:
        if v is None:
            return v
        if not v.startswith("+") or not v[1:].isdigit():
            raise ValueError("telefone deve estar em E.164, ex: +5511999999999")
        return v


class SolicitarOtpRequest(BaseModel):
    phone_e164: str | None = Field(default=None, max_length=20)
    email: EmailStr | None = None


class SolicitarOtpOut(BaseModel):
    enviado: bool
    validade_segundos: int
    # So preenchido fora de producao, para dar para testar sem provedor de SMS.
    codigo_de_teste: str | None = None


class EnrollRequest(BaseModel):
    enrollment_code: str = Field(min_length=4, max_length=24)


class StampEventOut(ORMModel):
    seq: int
    delta: int
    source: StampSource
    created_at: datetime


class CardOut(ORMModel):
    id: uuid.UUID
    status: CustomerCardStatus
    stamp_balance: int
    stamp_goal: int
    reward_label: str
    tenant_name: str
    design: dict[str, Any]
    stamp_mode: StampMode
    expires_at: datetime | None
    last_stamped_at: datetime | None


class CardDetail(CardOut):
    events: list[StampEventOut] = Field(default_factory=list)


class RotatingCodeOut(BaseModel):
    payload: str
    url: str
    qr_svg: str
    code: str
    period_seconds: int
    expires_in_seconds: int


# ==========================================================================
# Verificacao de CNPJ e senha (usadas pelo formulario, antes do submit)
# ==========================================================================
class ConsultaCnpjOut(BaseModel):
    cnpj: str
    cnpj_formatado: str
    status: str
    valido: bool
    disponivel: bool = True          # False se ja existe loja com este CNPJ
    razao_social: str | None = None
    nome_fantasia: str | None = None
    situacao: str | None = None
    municipio: str | None = None
    uf: str | None = None
    mensagem: str | None = None


class ChecagemSenhaRequest(BaseModel):
    password: str = Field(max_length=128)
    email: str | None = None
    trade_name: str | None = None
    cnpj: str | None = None


class ChecagemSenhaOut(BaseModel):
    valida: bool
    forca: int
    requisitos: dict[str, bool]
    erros: list[str] = Field(default_factory=list)


class AssetOut(ORMModel):
    id: uuid.UUID
    original_name: str
    content_type: str
    size_bytes: int
    width: int | None
    height: int | None
    created_at: datetime

    @property
    def url(self) -> str:
        return f"/api/v1/public/assets/{self.id}"
