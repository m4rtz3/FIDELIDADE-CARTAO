from __future__ import annotations

import enum

from sqlalchemy import Enum as SAEnum


def pg_enum(enum_cls: type[enum.Enum], name: str) -> SAEnum:
    """
    VARCHAR + CHECK em vez de ENUM nativo do Postgres.

    Motivo: adicionar um valor a um ENUM nativo exige ALTER TYPE, que não roda
    dentro de transação em versões antigas e complica rollback de migration.
    Com CHECK, evoluir é só um ALTER CONSTRAINT.
    """
    return SAEnum(
        enum_cls,
        name=name,
        native_enum=False,
        length=32,
        validate_strings=True,
        values_callable=lambda e: [m.value for m in e],
    )


class MembershipRole(str, enum.Enum):
    OWNER = "owner"          # dono do CNPJ: tudo, inclusive billing e convites
    ADMIN = "admin"          # cria/publica cartões, vê relatórios
    STAFF = "staff"          # atendente: só carimba e resgata
    VIEWER = "viewer"        # só leitura


class TenantStatus(str, enum.Enum):
    ACTIVE = "active"
    SUSPENDED = "suspended"
    DELETED = "deleted"


class TemplateVersionStatus(str, enum.Enum):
    DRAFT = "draft"          # rascunho, editável, sem QR de adesão válido
    PUBLISHED = "published"  # imutável, aceita adesões
    ARCHIVED = "archived"    # não aceita novas adesões; cartões existentes seguem


class StampMode(str, enum.Enum):
    """Como o carimbo é autorizado."""

    STORE_QR = "store_qr"            # loja gera QR efêmero, cliente escaneia
    CUSTOMER_QR = "customer_qr"      # cliente exibe QR rotativo, loja escaneia
    BOTH = "both"                    # os dois habilitados


class StampSource(str, enum.Enum):
    STORE_QR = "store_qr"
    CUSTOMER_QR = "customer_qr"
    MANUAL = "manual"                # atendente carimbou na mão (auditável)
    ADJUSTMENT = "adjustment"        # estorno / correção (delta negativo)


class CustomerCardStatus(str, enum.Enum):
    ACTIVE = "active"
    COMPLETED = "completed"          # bateu a meta, prêmio ainda não resgatado
    REDEEMED = "redeemed"
    EXPIRED = "expired"


class TokenMode(str, enum.Enum):
    STORE_QR = "store_qr"
    CUSTOMER_QR = "customer_qr"


class CnpjVerificationStatus(str, enum.Enum):
    """Resultado da consulta do CNPJ na Receita, guardado no tenant."""

    VERIFICADO = "verificado"
    NAO_VERIFICADO = "nao_verificado"   # API estava fora do ar; revisar depois
    IRREGULAR = "irregular"
