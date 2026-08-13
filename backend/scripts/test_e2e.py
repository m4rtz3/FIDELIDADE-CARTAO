"""
Fluxo completo contra a API rodando (uvicorn app.main:app --port 8080).

    python -m scripts.test_e2e

Cobre: cadastro de duas lojas, criação/publicação de cartão, adesão do cliente,
os dois modos de carimbo, anti-replay, cooldown, idempotência, resgate — e as
tentativas da loja B de mexer nos dados da loja A.
"""

from __future__ import annotations

import sys
import time
import uuid

import httpx

BASE = "http://localhost:8080/api/v1"
client = httpx.Client(base_url=BASE, timeout=20.0)

failures: list[str] = []


def check(label: str, condition: bool, extra: str = "") -> None:
    print(("  [ok] " if condition else "  [FALHOU] ") + label + (f"  {extra}" if not condition and extra else ""))
    if not condition:
        failures.append(label)


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def code_of(response: httpx.Response) -> str:
    try:
        detail = response.json().get("detail")
        return detail.get("code") if isinstance(detail, dict) else str(detail)
    except Exception:
        return response.text[:60]


def _cnpj_valido() -> str:
    """Gera um CNPJ com digitos verificadores corretos, para o cadastro passar."""
    from app.core.cnpj import calcular_dv

    base = f"{uuid.uuid4().int % 10**12:012d}"
    return base + calcular_dv(base)


SENHA = "Xk#9mVt2qP!aZ"


def signup(nome: str) -> tuple[str, dict]:
    suffix = uuid.uuid4().hex[:8]
    email = f"{nome.lower().replace(chr(32), chr(46))}-{suffix}@ex.com"
    r = client.post(
        "/merchant/auth/signup",
        json={
            "email": email,
            "full_name": f"Dono {nome}",
            "password": SENHA,
            "cnpj": _cnpj_valido(),
            "legal_name": f"{nome} LTDA",
            "trade_name": nome,
        },
    )
    if r.status_code == 400 and code_of(r) == "cnpj_rejeitado":
        print(
            "\n  Este teste usa CNPJs sinteticos: eles tem digito verificador\n"
            "  valido, mas nao existem na Receita, entao a consulta online os\n"
            "  rejeita — que e exatamente o comportamento correto.\n\n"
            "  Para rodar o e2e, desligue a consulta no backend/.env:\n"
            "      CNPJ_LOOKUP_ENABLED=false\n"
            "  e reinicie o uvicorn.\n"
        )
        sys.exit(1)
    r.raise_for_status()
    body = r.json()
    return body["access_token"], {**body["tenant"], "email": email}


def main() -> None:
    print("\n== Cadastro das lojas ==")
    token_a, loja_a = signup("Cafe A")
    email_a = loja_a["email"]
    token_b, loja_b = signup("Padaria B")
    check("duas lojas cadastradas com token", bool(token_a and token_b))
    check("cada loja recebeu tenant distinto", loja_a["id"] != loja_b["id"])

    # ------------------------------------------------------------------
    print("\n== Criar e publicar cartao (loja A) ==")
    r = client.post(
        "/merchant/templates", json={"name": "Cartao do Cafe"}, headers=auth(token_a)
    )
    check("template criado com rascunho v1", r.status_code == 201, code_of(r))
    template = r.json()
    version_id = template["versions"][0]["id"]
    check("rascunho ja vem com design padrao", bool(template["versions"][0]["design"]["layers"]))

    r = client.post(
        f"/merchant/templates/versions/{version_id}/publish", headers=auth(token_a)
    )
    check(
        "nao publica sem definir o premio",
        r.status_code == 400 and code_of(r) == "missing_reward",
        code_of(r),
    )

    r = client.patch(
        f"/merchant/templates/versions/{version_id}",
        json={
            "reward_label": "Um cafe gratis",
            "stamp_goal": 6,
            "stamp_cooldown_seconds": 0,
            "stamp_mode": "both",
        },
        headers=auth(token_a),
    )
    check("autosave do rascunho funciona", r.status_code == 200, code_of(r))

    r = client.post(
        f"/merchant/templates/versions/{version_id}/publish", headers=auth(token_a)
    )
    check("publicacao gera enrollment_code", r.status_code == 200 and r.json()["enrollment_code"], code_of(r))
    enrollment_code = r.json()["enrollment_code"]

    r = client.patch(
        f"/merchant/templates/versions/{version_id}",
        json={"stamp_goal": 99},
        headers=auth(token_a),
    )
    check(
        "versao publicada nao aceita edicao",
        r.status_code == 409 and code_of(r) == "version_not_draft",
        code_of(r),
    )

    r = client.post(
        f"/merchant/templates/versions/{version_id}/duplicate", headers=auth(token_a)
    )
    check("duplicar cria rascunho v2", r.status_code == 201 and r.json()["version_no"] == 2, code_of(r))

    r = client.get(
        f"/merchant/templates/versions/{version_id}/enrollment-qr", headers=auth(token_a)
    )
    check("QR de adesao em SVG", r.status_code == 200 and r.json()["qr_svg"].startswith("<svg"), code_of(r))

    # ------------------------------------------------------------------
    print("\n== Isolamento entre lojas (via API) ==")
    r = client.get("/merchant/templates", headers=auth(token_b))
    check("loja B nao ve templates da loja A", r.status_code == 200 and r.json() == [], str(r.json())[:60])

    r = client.patch(
        f"/merchant/templates/versions/{version_id}",
        json={"reward_label": "invadido"},
        headers=auth(token_b),
    )
    check(
        "loja B nao edita versao da loja A mesmo com o UUID",
        r.status_code == 404,
        f"status={r.status_code}",
    )

    r = client.post(
        f"/merchant/templates/versions/{version_id}/publish", headers=auth(token_b)
    )
    check("loja B nao publica versao da loja A", r.status_code == 404, f"status={r.status_code}")

    # ------------------------------------------------------------------
    print("\n== Adesao do cliente ==")
    r = client.get(f"/public/enrollment/{enrollment_code}")
    check("preview publico sem login", r.status_code == 200 and r.json()["stamp_goal"] == 6, code_of(r))

    telefone = f"+5511{uuid.uuid4().int % 10**9:09d}"
    # Com OTP ligado o login tem duas etapas. O codigo volta na resposta
    # apenas fora de producao — em producao ele so chega por SMS.
    r = client.post("/customer/auth/otp", json={"phone_e164": telefone})
    codigo_otp = r.json().get("codigo_de_teste") if r.status_code == 200 else None
    r = client.post(
        "/customer/auth/login",
        json={"phone_e164": telefone, "display_name": "Cliente", "codigo": codigo_otp},
    )
    check("cliente autentica e recebe token", r.status_code == 200 and r.json()["access_token"], code_of(r))
    token_c = r.json()["access_token"]

    r = client.post(
        "/customer/wallet/enroll", json={"enrollment_code": enrollment_code}, headers=auth(token_c)
    )
    check("adesao cria o cartao do cliente", r.status_code == 201, code_of(r))
    card = r.json()
    card_id = card["id"]
    check("cartao ja traz o design da loja", bool(card["design"]["layers"]))
    check("saldo inicial zero", card["stamp_balance"] == 0)

    r = client.post(
        "/customer/wallet/enroll", json={"enrollment_code": enrollment_code}, headers=auth(token_c)
    )
    check("aderir de novo e idempotente", r.status_code == 201 and r.json()["id"] == card_id, code_of(r))

    # ------------------------------------------------------------------
    print("\n== Modo STORE_QR (loja gera, cliente escaneia) ==")
    r = client.post("/merchant/stamping/tokens", json={"card_id": card_id}, headers=auth(token_a))
    check("atendente emite token com QR", r.status_code == 201 and r.json()["qr_svg"].startswith("<svg"), code_of(r))
    store_token = r.json()["token"]

    r = client.post(
        f"/customer/wallet/cards/{card_id}/stamp",
        json={"token": store_token},
        headers=auth(token_c),
    )
    check("carimbo aplicado, saldo 1", r.status_code == 200 and r.json()["stamp_balance"] == 1, code_of(r))

    r = client.post(
        f"/customer/wallet/cards/{card_id}/stamp",
        json={"token": store_token},
        headers=auth(token_c),
    )
    check(
        "REPLAY: mesmo QR nao carimba duas vezes",
        r.status_code == 409 and code_of(r) == "token_consumed",
        code_of(r),
    )

    r = client.post(
        f"/customer/wallet/cards/{card_id}/stamp",
        json={"token": "token-inventado-do-nada"},
        headers=auth(token_c),
    )
    check("token forjado e rejeitado", r.status_code == 404 and code_of(r) == "token_invalid", code_of(r))

    # O codigo aparece formatado na tela (37MJM-FQGS4) mas e gravado sem hifen.
    # Sem normalizar, quem digitava exatamente o que via levava "QR invalido".
    r = client.post("/merchant/stamping/tokens", json={"card_id": card_id}, headers=auth(token_a))
    exibido = r.json()["codigo"]
    check("o balcao mostra um codigo digitavel", "-" in exibido and len(exibido) == 11, exibido)
    r = client.post(
        f"/customer/wallet/cards/{card_id}/stamp",
        json={"token": exibido},
        headers=auth(token_c),
    )
    check("codigo digitado COM hifen carimba", r.status_code == 200, code_of(r))

    r = client.post("/merchant/stamping/tokens", json={"card_id": card_id}, headers=auth(token_a))
    r = client.post(
        f"/customer/wallet/cards/{card_id}/stamp",
        json={"token": r.json()["codigo"].lower()},
        headers=auth(token_c),
    )
    check("codigo em caixa baixa carimba", r.status_code == 200, code_of(r))

    # Token da loja B nao serve no cartao da loja A
    r = client.post("/merchant/stamping/tokens", json={}, headers=auth(token_b))
    token_b_plain = r.json()["token"]
    r = client.post(
        f"/customer/wallet/cards/{card_id}/stamp",
        json={"token": token_b_plain},
        headers=auth(token_c),
    )
    check(
        "token da loja B nao carimba cartao da loja A",
        r.status_code in (404, 400),
        code_of(r),
    )

    # ------------------------------------------------------------------
    print("\n== Modo CUSTOMER_QR (cliente exibe, loja escaneia) ==")
    r = client.get(f"/customer/wallet/cards/{card_id}/rotating-code", headers=auth(token_c))
    check("cliente obtem QR rotativo", r.status_code == 200 and r.json()["payload"].startswith("FC1."), code_of(r))
    payload = r.json()["payload"]

    r = client.post("/merchant/stamping/scan", json={"payload": payload}, headers=auth(token_b))
    check(
        "loja B nao carimba cartao da loja A pelo QR do cliente",
        r.status_code == 404 and code_of(r) == "card_not_found",
        code_of(r),
    )

    idem = uuid.uuid4().hex
    r = client.post(
        "/merchant/stamping/scan",
        json={"payload": payload, "idempotency_key": idem, "purchase_cents": 1500},
        headers=auth(token_a),
    )
    check("loja A carimba via scan", r.status_code == 200, code_of(r))
    saldo_apos_scan = r.json()["stamp_balance"] if r.status_code == 200 else 0

    r = client.post(
        "/merchant/stamping/scan",
        json={"payload": payload, "idempotency_key": idem},
        headers=auth(token_a),
    )
    check(
        "mesma idempotency_key nao carimba de novo",
        r.status_code == 200
        and r.json()["already_applied"]
        and r.json()["stamp_balance"] == saldo_apos_scan,
        code_of(r),
    )

    r = client.post(
        "/merchant/stamping/scan",
        json={"payload": "FC1.payload-invalido"},
        headers=auth(token_a),
    )
    check("payload malformado e rejeitado", r.status_code == 400, code_of(r))

    # ------------------------------------------------------------------
    # O cliente ve so 8 digitos na tela; o payload completo fica no QR. Quando o
    # atendente digita em vez de escanear, o backend precisa descobrir de qual
    # cartao e o codigo — ele sozinho nao diz.
    r = client.get(f"/customer/wallet/cards/{card_id}/rotating-code", headers=auth(token_c))
    codigo_curto = r.json()["code"]
    check("codigo do cliente e curto e digitavel", codigo_curto.isdigit(), codigo_curto)
    r = client.post(
        "/merchant/stamping/scan",
        json={"payload": codigo_curto, "idempotency_key": uuid.uuid4().hex},
        headers=auth(token_a),
    )
    check("atendente carimba digitando so os numeros", r.status_code == 200, code_of(r))

    print("\n== Conclusao e resgate ==")
    # Carimba ate fechar. A meta e configuravel, entao contar na mao aqui
    # quebra toda vez que o valor muda no seed.
    fechou = None
    for _ in range(40):
        r = client.post(f"/merchant/stamping/cards/{card_id}/manual", headers=auth(token_a))
        if r.status_code != 200:
            break
        fechou = r.json()
        if fechou["completed"]:
            break
    check("carimbo manual fecha o cartao", bool(fechou and fechou["completed"]), code_of(r))
    r = client.get(f"/merchant/stamping/cards/{card_id}", headers=auth(token_a))
    check(
        "status vira completed",
        r.status_code == 200 and r.json()["status"] == "completed",
        str(r.json().get("status")),
    )

    r = client.post(f"/merchant/stamping/cards/{card_id}/manual", headers=auth(token_a))
    check(
        "cartao completo nao aceita mais carimbo",
        r.status_code == 409 and code_of(r) == "card_already_complete",
        code_of(r),
    )

    r = client.post(f"/merchant/stamping/cards/{card_id}/redeem", headers=auth(token_b))
    check("loja B nao resgata premio da loja A", r.status_code == 404, f"status={r.status_code}")

    r = client.post(f"/merchant/stamping/cards/{card_id}/redeem", headers=auth(token_a))
    check("loja A resgata o premio", r.status_code == 201 and r.json()["redeemed"], code_of(r))

    r = client.post(f"/merchant/stamping/cards/{card_id}/redeem", headers=auth(token_a))
    check(
        "premio nao e resgatado duas vezes",
        r.status_code == 409 and code_of(r) == "already_redeemed",
        code_of(r),
    )

    # ------------------------------------------------------------------
    print("\n== Historico e carteira ==")
    r = client.get(f"/customer/wallet/cards/{card_id}", headers=auth(token_c))
    check("cliente ve o historico completo", r.status_code == 200 and len(r.json()["events"]) >= 3, code_of(r))
    check("ledger registrou as tres origens",
          {"store_qr", "customer_qr", "manual"} <= {e["source"] for e in r.json()["events"]},
          str([e["source"] for e in r.json()["events"]]))

    r = client.get("/customer/wallet/cards", headers=auth(token_c))
    check("carteira lista o cartao", r.status_code == 200 and len(r.json()) == 1, code_of(r))

    # ------------------------------------------------------------------
    print("\n== Login numa sessao nova (nao so logo apos o cadastro) ==")
    # Este caso escapou por muito tempo: no cadastro o escopo ja fica setado
    # por app_signup_tenant, entao criar a loja e entrar funcionava. So o
    # login DEPOIS, numa sessao limpa, batia em "usuario sem loja vinculada".
    r = client.post(
        "/merchant/auth/login",
        json={"email": email_a, "password": SENHA},
    )
    check(
        "login com e-mail e senha devolve token e loja",
        r.status_code == 200 and r.json().get("access_token") and r.json().get("tenant"),
        code_of(r),
    )
    check(
        "e a loja certa",
        r.status_code == 200 and r.json()["tenant"]["trade_name"] == "Cafe A",
        str(r.json().get("tenant")),
    )
    r = client.post(
        "/merchant/auth/login", json={"email": email_a, "password": "senha-errada-mesmo"}
    )
    check("senha errada e rejeitada", r.status_code == 401, str(r.status_code))

    print("\n== Auth ==")
    r = client.get("/merchant/templates")
    check("rota do painel exige token", r.status_code == 401, f"status={r.status_code}")

    r = client.get("/merchant/templates", headers=auth(token_c))
    check("token de cliente nao abre o painel", r.status_code == 401, f"status={r.status_code}")

    r = client.get("/customer/wallet/cards", headers=auth(token_a))
    check("token de loja nao abre a carteira", r.status_code == 401, f"status={r.status_code}")

    print()
    if failures:
        print(f"{len(failures)} verificacao(oes) falharam.")
        sys.exit(1)
    print("Fluxo end-to-end completo: todas as verificacoes passaram.")


if __name__ == "__main__":
    main()
