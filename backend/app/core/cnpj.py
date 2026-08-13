"""
Validacao de CNPJ que nao depende de rede.

Cobre o CNPJ numerico classico e o ALFANUMERICO, que entrou em vigor em
julho/2026 (IN RFB 2.229/2024): as 12 primeiras posicoes passam a aceitar
letras, os 2 digitos verificadores continuam numericos. O calculo do DV usa o
valor ASCII do caractere menos 48 — para digitos isso da o proprio numero, e
para letras da 17..42. Ou seja, o mesmo algoritmo serve para os dois formatos.
"""

from __future__ import annotations

import re

# Pesos diferentes para cada digito verificador: o segundo inclui uma posicao
# a mais (o proprio primeiro DV), entao a serie comeca em 6.
PESOS_DV1 = (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
PESOS_DV2 = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
_LIMPEZA = re.compile(r"[^0-9A-Za-z]")
_VALIDO = re.compile(r"^[0-9A-Z]{12}[0-9]{2}$")


class CnpjInvalido(ValueError):
    """CNPJ malformado ou com digito verificador errado."""


def limpar(cnpj: str) -> str:
    """Remove pontuacao e normaliza para maiusculo."""
    return _LIMPEZA.sub("", cnpj or "").upper()


def _valor(caractere: str) -> int:
    return ord(caractere) - 48


def _digito(base: str) -> int:
    pesos = PESOS_DV1 if len(base) == 12 else PESOS_DV2
    if len(base) != len(pesos):
        raise CnpjInvalido("Tamanho invalido para calculo do digito verificador.")
    soma = sum(_valor(c) * p for c, p in zip(base, pesos))
    resto = soma % 11
    return 0 if resto < 2 else 11 - resto


def calcular_dv(base12: str) -> str:
    """Recebe as 12 primeiras posicoes e devolve os 2 digitos verificadores."""
    base12 = base12.upper()
    d1 = _digito(base12)
    d2 = _digito(base12 + str(d1))
    return f"{d1}{d2}"


def validar(cnpj: str) -> str:
    """
    Valida e devolve o CNPJ limpo (14 caracteres).

    Levanta CnpjInvalido com uma mensagem que pode ir direto para a tela.
    """
    limpo = limpar(cnpj)

    if len(limpo) != 14:
        raise CnpjInvalido("O CNPJ precisa ter 14 caracteres.")

    if not _VALIDO.match(limpo):
        raise CnpjInvalido(
            "Formato invalido: as 12 primeiras posicoes aceitam numeros e "
            "letras, e as 2 ultimas precisam ser numeros."
        )

    # 00000000000000, 11111111111111 etc. passam no calculo do DV mas nao
    # existem. Precisa ser barrado explicitamente.
    if len(set(limpo)) == 1:
        raise CnpjInvalido("Este CNPJ nao existe.")

    if limpo[12:] != calcular_dv(limpo[:12]):
        raise CnpjInvalido("Digito verificador invalido. Confira se digitou certo.")

    return limpo


def eh_valido(cnpj: str) -> bool:
    try:
        validar(cnpj)
        return True
    except CnpjInvalido:
        return False


def formatar(cnpj: str) -> str:
    """00.000.000/0000-00"""
    c = limpar(cnpj)
    if len(c) != 14:
        return cnpj
    return f"{c[:2]}.{c[2:5]}.{c[5:8]}/{c[8:12]}-{c[12:]}"
