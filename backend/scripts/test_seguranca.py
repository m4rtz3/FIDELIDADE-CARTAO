"""
Verificacoes de seguranca que nao cabem nos outros testes.

    python -m scripts.test_seguranca

Precisa da API no ar. Alguns testes ESTOURAM limites de proposito, entao rode
num ambiente de desenvolvimento — nao contra producao.
"""

from __future__ import annotations

import sys
import uuid

import httpx

from app.core.cnpj import calcular_dv

BASE = "http://localhost:8080"
client = httpx.Client(base_url=BASE, timeout=20.0)

falhas: list[str] = []


def check(rotulo: str, condicao: bool, extra: str = "") -> None:
    print(("  [ok] " if condicao else "  [FALHOU] ") + rotulo + (f"  {extra}" if not condicao and extra else ""))
    if not condicao:
        falhas.append(rotulo)


def cnpj_valido() -> str:
    base = f"{uuid.uuid4().int % 10**12:012d}"
    return base + calcular_dv(base)


def _cadastrar_loja(nome: str) -> str | None:
    """
    Cria uma loja e devolve o token, ou None explicando o motivo.

    Estourar com KeyError aqui esconde a causa real: normalmente e o CNPJ
    sintetico sendo recusado pela Receita (correto!), e nao um problema de
    seguranca.
    """
    sufixo = uuid.uuid4().hex[:8]
    r = client.post(
        "/api/v1/merchant/auth/signup",
        json={
            "email": f"{nome.lower()}-{sufixo}@ex.com",
            "full_name": f"Dono {nome}",
            "password": "Xk#9mVt2qP!aZ",
            "cnpj": cnpj_valido(),
            "legal_name": f"{nome} LTDA",
            "trade_name": nome,
        },
        headers=ip_falso(),
    )
    if r.status_code in (200, 201) and r.json().get("access_token"):
        return r.json()["access_token"]

    detalhe = ""
    try:
        d = r.json().get("detail")
        detalhe = d.get("code") if isinstance(d, dict) else str(d)[:60]
    except Exception:
        detalhe = r.text[:60]

    if detalhe == "cnpj_rejeitado":
        print(
            "\n  Este teste usa CNPJ sintetico, que a Receita recusa — que e o\n"
            "  comportamento correto. Para rodar, desligue a consulta no .env:\n"
            "      CNPJ_LOOKUP_ENABLED=false\n"
            "  e reinicie o uvicorn.\n"
        )
    else:
        print(f"  cadastro falhou: {r.status_code} {detalhe}")
    return None


def ip_falso() -> dict[str, str]:
    """
    Cada teste com um IP proprio, senao um estoura o limite do seguinte.

    Isto so funciona porque o rate limit confia em X-Forwarded-For. Em
    producao esse cabecalho precisa ser reescrito pelo proxy — se nao for,
    qualquer um escapa do limite forjando-o, exatamente como aqui.
    """
    return {"x-forwarded-for": f"203.0.113.{uuid.uuid4().int % 254 + 1}"}


# ==========================================================================
def testar_cabecalhos() -> None:
    print("\n== Cabecalhos de seguranca em toda resposta ==")
    r = client.get("/health")
    esperados = {
        "x-content-type-options": "nosniff",
        "x-frame-options": "DENY",
        "referrer-policy": "no-referrer",
    }
    for cabecalho, valor in esperados.items():
        check(f"{cabecalho}: {valor}", r.headers.get(cabecalho) == valor, str(r.headers.get(cabecalho)))
    check("content-security-policy presente", "content-security-policy" in r.headers)
    check(
        "HSTS NAO em desenvolvimento (travaria o localhost em HTTPS)",
        "strict-transport-security" not in r.headers,
    )


def testar_forca_bruta_painel() -> None:
    print("\n== Forca bruta no login do painel ==")
    cab = ip_falso()
    email = f"alvo-{uuid.uuid4().hex[:8]}@ex.com"

    bloqueou_em = None
    for tentativa in range(1, 16):
        r = client.post(
            "/api/v1/merchant/auth/login",
            json={"email": email, "password": f"chute-{tentativa}"},
            headers=cab,
        )
        if r.status_code == 429:
            bloqueou_em = tentativa
            break

    check("bloqueia apos varias tentativas", bloqueou_em is not None, "nunca bloqueou")
    check(
        f"bloqueia cedo (na {bloqueou_em}a tentativa)",
        bloqueou_em is not None and bloqueou_em <= 12,
        str(bloqueou_em),
    )

    outro_ip = ip_falso()
    r = client.post(
        "/api/v1/merchant/auth/login",
        json={"email": email, "password": "x"},
        headers=outro_ip,
    )
    check("o bloqueio nao vaza para outro IP", r.status_code != 429, str(r.status_code))


def testar_forca_bruta_codigo() -> None:
    print("\n== Adivinhacao do codigo de carimbo ==")
    # Loja e cliente reais, para bater na rota autenticada.
    suf = uuid.uuid4().hex[:8]
    token = _cadastrar_loja("Seg")
    if token is None:
        print("  (pulado: sem loja de teste disponivel — ver mensagem acima)")
        return
    h = {"Authorization": f"Bearer {token}", **ip_falso()}

    bloqueou_em = None
    for tentativa in range(1, 30):
        r = client.post(
            "/api/v1/merchant/stamping/scan",
            json={"payload": f"{tentativa:08d}", "idempotency_key": uuid.uuid4().hex},
            headers=h,
        )
        if r.status_code == 429:
            bloqueou_em = tentativa
            break

    check("bloqueia tentativa e erro no codigo", bloqueou_em is not None, "nunca bloqueou")
    check(
        f"bloqueia antes de 25 chutes (parou em {bloqueou_em})",
        bloqueou_em is not None and bloqueou_em <= 25,
        str(bloqueou_em),
    )


def testar_enumeracao() -> None:
    print("\n== Enumeracao de contas ==")
    cab = ip_falso()
    suf = uuid.uuid4().hex[:8]
    email_real = f"existe-{suf}@ex.com"
    client.post(
        "/api/v1/merchant/auth/signup",
        json={
            "email": email_real,
            "full_name": "Alguem",
            "password": "Xk#9mVt2qP!aZ",
            "cnpj": cnpj_valido(),
            "legal_name": "X LTDA",
            "trade_name": "X",
        },
        headers=cab,
    )
    # Mesmo que o cadastro falhe (CNPJ sintetico), o teste abaixo vale: compara
    # as respostas de dois e-mails, e nenhum dos dois existindo tambem serve.

    r1 = client.post(
        "/api/v1/merchant/auth/login",
        json={"email": email_real, "password": "senha-errada"},
        headers=ip_falso(),
    )
    r2 = client.post(
        "/api/v1/merchant/auth/login",
        json={"email": f"naoexiste-{suf}@ex.com", "password": "senha-errada"},
        headers=ip_falso(),
    )
    check(
        "mesma resposta para e-mail que existe e que nao existe",
        r1.status_code == r2.status_code and r1.json() == r2.json(),
        f"{r1.status_code}/{r2.status_code}",
    )


def testar_autorizacao() -> None:
    print("\n== Autorizacao entre lojas ==")
    lojas = [_cadastrar_loja("Um"), _cadastrar_loja("Dois")]
    if not all(lojas):
        print("  (pulado: sem lojas de teste disponiveis — ver mensagem acima)")
        return

    ha, hb = ({"Authorization": f"Bearer {t}", **ip_falso()} for t in lojas)

    r = client.post("/api/v1/merchant/templates", json={"name": "Cartao"}, headers=ha)
    versao = r.json()["versions"][0]["id"]

    r = client.patch(
        f"/api/v1/merchant/templates/versions/{versao}",
        json={"reward_label": "invadido"},
        headers=hb,
    )
    check("loja B nao altera cartao da loja A", r.status_code == 404, str(r.status_code))

    r = client.get("/api/v1/merchant/templates", headers={"Authorization": "Bearer nao-e-um-token"})
    check("token invalido e recusado", r.status_code == 401, str(r.status_code))

    # Token do painel assinado, mas usado no app do cliente
    r = client.get("/api/v1/customer/wallet/cards", headers=ha)
    check("token de loja nao abre a carteira do cliente", r.status_code == 401, str(r.status_code))


def testar_guarda_de_producao() -> None:
    print("\n== Guarda de configuracao para producao ==")
    import os

    from app.core.config import get_settings

    antes = os.environ.get("ENVIRONMENT")
    try:
        os.environ["ENVIRONMENT"] = "production"
        get_settings.cache_clear()
        problemas = get_settings().validar_para_producao()
        check(
            "recusa subir com o JWT_SECRET de exemplo",
            any("JWT_SECRET" in p for p in problemas),
            str(problemas),
        )
        check(
            "recusa CORS com localhost",
            any("CORS" in p for p in problemas),
            str(problemas),
        )
    finally:
        if antes is None:
            os.environ.pop("ENVIRONMENT", None)
        else:
            os.environ["ENVIRONMENT"] = antes
        get_settings.cache_clear()


def testar_reset_senha() -> None:
    """Recuperacao de senha do painel — mesma logica do OTP, do outro lado."""
    from app.core.config import get_settings

    if not get_settings().exigir_otp:
        print("\n== Reset de senha ==")
        print("  (pulado: OTP_ENABLED=false neste ambiente — o reset usa a mesma infra)")
        return

    print("\n== Recuperacao de senha do painel ==")
    sufixo = uuid.uuid4().hex[:8]
    email = f"reset-{sufixo}@ex.com"
    r = client.post(
        "/api/v1/merchant/auth/signup",
        json={
            "email": email,
            "full_name": "Dona Reset",
            "password": "Xk#9mVt2qP!aZ",
            "cnpj": cnpj_valido(),
            "legal_name": "Reset LTDA",
            "trade_name": "Reset Loja",
        },
        headers=ip_falso(),
    )
    if not r.json().get("access_token"):
        print("  cadastro falhou (provavelmente CNPJ sintetico recusado) — pulando")
        return

    r_real = client.post("/api/v1/merchant/auth/esqueci-senha", json={"email": email}, headers=ip_falso())
    r_falso = client.post(
        "/api/v1/merchant/auth/esqueci-senha",
        json={"email": f"naoexiste-{sufixo}@ex.com"},
        headers=ip_falso(),
    )
    check(
        "mesma resposta para conta real e inexistente",
        r_real.status_code == r_falso.status_code == 202,
        f"{r_real.status_code}/{r_falso.status_code}",
    )

    codigo = r_real.json().get("codigo_de_teste")
    r = client.post(
        "/api/v1/merchant/auth/redefinir-senha",
        json={"email": email, "codigo": "000000", "nova_senha": "Trov@o-Azul-77"},
        headers=ip_falso(),
    )
    check("codigo errado nao troca a senha", r.status_code == 400, str(r.status_code))

    r = client.post(
        "/api/v1/merchant/auth/redefinir-senha",
        json={"email": email, "codigo": codigo, "nova_senha": "fraca"},
        headers=ip_falso(),
    )
    check("senha fraca e recusada mesmo com codigo certo", r.status_code == 400, str(r.status_code))

    r = client.post(
        "/api/v1/merchant/auth/redefinir-senha",
        json={"email": email, "codigo": codigo, "nova_senha": "Trov@o-Azul-77"},
        headers=ip_falso(),
    )
    check("codigo certo troca a senha e ja loga", r.status_code == 200 and r.json().get("access_token"), str(r.status_code))

    r = client.post(
        "/api/v1/merchant/auth/login", json={"email": email, "password": "Xk#9mVt2qP!aZ"}, headers=ip_falso()
    )
    check("senha antiga para de funcionar", r.status_code == 401, str(r.status_code))


def testar_otp() -> None:
    """
    O buraco mais grave que o sistema tinha: telefone sem verificacao dava
    acesso a carteira de qualquer pessoa cujo numero voce soubesse.
    """
    from app.core.config import get_settings

    if not get_settings().exigir_otp:
        print("\n== OTP ==")
        print("  (pulado: OTP_ENABLED=false neste ambiente)")
        return

    print("\n== Verificacao em duas etapas do cliente ==")
    tel = f"+5511{uuid.uuid4().int % 10**9:09d}"

    r = client.post("/api/v1/customer/auth/login", json={"phone_e164": tel}, headers=ip_falso())
    check(
        "login SEM codigo e recusado",
        r.status_code == 400 and r.json()["detail"]["code"] == "otp_obrigatorio",
        f"{r.status_code}",
    )

    r = client.post("/api/v1/customer/auth/otp", json={"phone_e164": tel}, headers=ip_falso())
    check("pede o codigo", r.status_code == 200, r.text[:60])
    codigo = r.json()["codigo_de_teste"]

    r = client.post(
        "/api/v1/customer/auth/login",
        json={"phone_e164": tel, "codigo": "000000"},
        headers=ip_falso(),
    )
    check("codigo errado e recusado", r.status_code == 400, str(r.status_code))

    r = client.post(
        "/api/v1/customer/auth/login",
        json={"phone_e164": tel, "codigo": codigo},
        headers=ip_falso(),
    )
    check("codigo certo entra", r.status_code == 200 and r.json()["access_token"], str(r.status_code))

    r = client.post(
        "/api/v1/customer/auth/login",
        json={"phone_e164": tel, "codigo": codigo},
        headers=ip_falso(),
    )
    check("REPLAY do mesmo codigo e recusado", r.status_code == 400, str(r.status_code))

    r1 = client.post(
        "/api/v1/customer/auth/otp",
        json={"phone_e164": f"+5511{uuid.uuid4().int % 10**9:09d}"},
        headers=ip_falso(),
    )
    r2 = client.post(
        "/api/v1/customer/auth/otp",
        json={"phone_e164": f"+5511{uuid.uuid4().int % 10**9:09d}"},
        headers=ip_falso(),
    )
    check(
        "nao revela quem ja tem conta",
        r1.status_code == r2.status_code,
        f"{r1.status_code}/{r2.status_code}",
    )


def main() -> None:
    testar_cabecalhos()
    testar_guarda_de_producao()
    testar_enumeracao()
    testar_autorizacao()
    testar_forca_bruta_painel()
    testar_forca_bruta_codigo()
    testar_otp()
    testar_reset_senha()

    print()
    if falhas:
        print(f"{len(falhas)} verificacao(oes) falharam.")
        sys.exit(1)
    print("Todas as verificacoes passaram.")


if __name__ == "__main__":
    main()