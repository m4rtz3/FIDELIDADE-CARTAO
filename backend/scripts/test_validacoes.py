"""
Testes de CNPJ e senha.

    python -m scripts.test_validacoes

A consulta externa e simulada com httpx.MockTransport: nao depende de rede nem
gasta o rate limit da BrasilAPI, e permite testar os cenarios que na vida real
sao dificeis de reproduzir (CNPJ baixado, API fora do ar, rate limit).
"""

from __future__ import annotations

import asyncio
import sys

import httpx

from app.core.cnpj import CnpjInvalido, calcular_dv, eh_valido, validar
from app.core.password_policy import avaliar
from app.services import cnpj_lookup
from app.services.cnpj_lookup import StatusConsulta

falhas: list[str] = []


def check(rotulo: str, condicao: bool, extra: str = "") -> None:
    print(("  [ok] " if condicao else "  [FALHOU] ") + rotulo + (f"  {extra}" if not condicao and extra else ""))
    if not condicao:
        falhas.append(rotulo)


# ==========================================================================
def testar_cnpj_offline() -> None:
    print("\n== CNPJ: digitos verificadores ==")

    validos = ["11.222.333/0001-81", "00.000.000/0001-91", "65.083.522/0001-40"]
    for c in validos:
        check(f"aceita CNPJ valido {c}", eh_valido(c))

    check(
        "aceita sem pontuacao",
        validar("65083522000140") == "65083522000140",
    )

    invalidos = {
        "11.222.333/0001-82": "digito verificador trocado",
        "65.083.522/0001-41": "segundo DV errado",
        "00000000000000": "todos os digitos iguais",
        "11111111111111": "todos os digitos iguais",
        "123": "curto demais",
        "": "vazio",
        "abcdefghijklmn": "letras nos DVs",
    }
    for c, motivo in invalidos.items():
        check(f"rejeita: {motivo}", not eh_valido(c), repr(c))

    print("\n== CNPJ alfanumerico (vigente desde jul/2026) ==")
    base = "A1B2C3D4E5F6"
    alfa = base + calcular_dv(base)
    check(f"aceita alfanumerico valido ({alfa})", eh_valido(alfa))
    check("rejeita alfanumerico com DV errado", not eh_valido(base + "00"))
    check(
        "rejeita letra na posicao de DV",
        not eh_valido(base + "AB"),
    )


# ==========================================================================
def testar_senha() -> None:
    print("\n== Senha: composicao ==")
    contexto = {
        "email": "giovannasouzagomes@gmail.com",
        "loja": "Lojinha Teste",
        "cnpj": "65.083.522/0001-40",
    }

    fracas = {
        "curta": "Ab#1c",
        "so minuscula": "abcdefghijk",
        "sem maiuscula": "abcdef@123",
        "sem numero": "AbcdefGh@ij",
        "sem especial": "Abcdefgh123",
        "senha comum": "Senha@123456",
        "sequencia numerica": "Xk#abcd1234",
        "repeticao": "Ab#aaaa1234",
    }
    for motivo, senha in fracas.items():
        check(f"barra senha {motivo}", not avaliar(senha, contexto).valida, repr(senha))

    print("\n== Senha: dados pessoais ==")
    contextuais = {
        "contem o e-mail": "Giovanna@2026",
        "contem parte do e-mail": "giOvanna#77x",
        "contem o nome da loja": "Lojinha@Teste9",
        "contem a raiz do CNPJ": "65083522Ab@",
    }
    for motivo, senha in contextuais.items():
        check(f"barra senha que {motivo}", not avaliar(senha, contexto).valida, repr(senha))

    print("\n== Senha: aprovadas ==")
    fortes = ["Xk#9mVt2qP!", "Trov@o-Azul-77", "Cafe!Quente#42", "p@Ssaro-Verde-9"]
    for senha in fortes:
        resultado = avaliar(senha, contexto)
        check(f"aceita senha forte {senha!r}", resultado.valida, str(resultado.erros))
        check(f"forca alta para {senha!r}", resultado.forca >= 3, f"forca={resultado.forca}")

    print("\n== Senha: feedback para a tela ==")
    parcial = avaliar("abcdefghij", contexto)
    check("marca requisito de minuscula como atendido", parcial.requisitos["minuscula"])
    check("marca requisito de maiuscula como faltando", not parcial.requisitos["maiuscula"])
    check("devolve um erro por requisito faltando", len(parcial.erros) >= 3, str(parcial.erros))


# ==========================================================================
def _cliente_falso(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def testar_consulta() -> None:
    print("\n== Consulta na Receita (simulada) ==")
    cnpj = "65.083.522/0001-40"

    def ativa(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "razao_social": "LOJA TESTE COMERCIO LTDA",
            "nome_fantasia": "Lojinha Teste",
            "descricao_situacao_cadastral": "ATIVA",
            "municipio": "SAO PAULO",
            "uf": "SP",
        })

    cnpj_lookup.limpar_cache()
    async with _cliente_falso(ativa) as c:
        r = await cnpj_lookup.consultar(cnpj, cliente=c)
    check("CNPJ ativo vira VERIFICADO", r.status is StatusConsulta.VERIFICADO, r.status.value)
    check("traz a razao social da Receita", r.razao_social == "LOJA TESTE COMERCIO LTDA", str(r.razao_social))
    check("nao bloqueia cadastro", not r.bloqueia_cadastro)

    def inexistente(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"message": "CNPJ nao encontrado"})

    cnpj_lookup.limpar_cache()
    async with _cliente_falso(inexistente) as c:
        r = await cnpj_lookup.consultar(cnpj, cliente=c)
    check("CNPJ inexistente vira NAO_ENCONTRADO", r.status is StatusConsulta.NAO_ENCONTRADO)
    check("CNPJ inexistente BLOQUEIA o cadastro", r.bloqueia_cadastro)

    for descricao in ("BAIXADA", "INAPTA", "SUSPENSA", "NULA"):
        def irregular(request: httpx.Request, d=descricao) -> httpx.Response:
            return httpx.Response(200, json={
                "razao_social": "EMPRESA X",
                "descricao_situacao_cadastral": d,
            })

        cnpj_lookup.limpar_cache()
        async with _cliente_falso(irregular) as c:
            r = await cnpj_lookup.consultar(cnpj, cliente=c)
        check(f"CNPJ {descricao} bloqueia o cadastro", r.bloqueia_cadastro, r.status.value)

    def fora_do_ar(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("sem rede")

    cnpj_lookup.limpar_cache()
    async with _cliente_falso(fora_do_ar) as c:
        r = await cnpj_lookup.consultar(cnpj, cliente=c)
    check("API fora do ar vira INDISPONIVEL", r.status is StatusConsulta.INDISPONIVEL)
    check("API fora do ar NAO bloqueia o cadastro", not r.bloqueia_cadastro)
    check("API fora do ar tambem nao marca como verificado", not r.verificado)

    def rate_limit(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={})

    cnpj_lookup.limpar_cache()
    async with _cliente_falso(rate_limit) as c:
        r = await cnpj_lookup.consultar(cnpj, cliente=c)
    check("rate limit nao bloqueia o cadastro", not r.bloqueia_cadastro, r.status.value)

    print("\n== Cache ==")
    chamadas = {"n": 0}

    def contando(request: httpx.Request) -> httpx.Response:
        chamadas["n"] += 1
        return httpx.Response(200, json={"razao_social": "X", "descricao_situacao_cadastral": "ATIVA"})

    cnpj_lookup.limpar_cache()
    async with _cliente_falso(contando) as c:
        await cnpj_lookup.consultar(cnpj, cliente=c)
        await cnpj_lookup.consultar(cnpj, cliente=c)
        await cnpj_lookup.consultar(cnpj, cliente=c)
    check("consulta repetida usa cache (1 chamada de rede)", chamadas["n"] == 1, f"chamadas={chamadas['n']}")

    chamadas["n"] = 0

    def caindo(request: httpx.Request) -> httpx.Response:
        chamadas["n"] += 1
        raise httpx.ConnectError("sem rede")

    cnpj_lookup.limpar_cache()
    async with _cliente_falso(caindo) as c:
        await cnpj_lookup.consultar(cnpj, cliente=c)
        await cnpj_lookup.consultar(cnpj, cliente=c)
    check(
        "indisponibilidade NAO entra em cache (tenta de novo)",
        chamadas["n"] == 2,
        f"chamadas={chamadas['n']}",
    )

    print("\n== Nao gasta rede com CNPJ invalido ==")
    chamadas["n"] = 0
    cnpj_lookup.limpar_cache()
    try:
        async with _cliente_falso(contando) as c:
            await cnpj_lookup.consultar("11.222.333/0001-82", cliente=c)
        check("CNPJ com DV errado levanta erro antes da rede", False, "nao levantou")
    except CnpjInvalido:
        check("CNPJ com DV errado levanta erro antes da rede", chamadas["n"] == 0)


def main() -> None:
    testar_cnpj_offline()
    testar_senha()
    asyncio.run(testar_consulta())

    print()
    if falhas:
        print(f"{len(falhas)} verificacao(oes) falharam.")
        sys.exit(1)
    print("Todas as verificacoes passaram.")


if __name__ == "__main__":
    main()
