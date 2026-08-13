"""
Politica de senha.

O objetivo nao e "muitas regras", e evitar as senhas que caem primeiro num
ataque de dicionario. Por isso, alem dos requisitos de composicao, ha checagens
contextuais: senha nao pode conter o e-mail, o nome da loja nem o CNPJ — sao
justamente os palpites que um atacante tenta antes de qualquer forca bruta.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

TAMANHO_MINIMO = 10
TAMANHO_MAXIMO = 128
MAX_REPETIDOS = 2  # "aaa" reprovado, "aa" aceito

MINUSCULA = re.compile(r"[a-z]")
MAIUSCULA = re.compile(r"[A-Z]")
DIGITO = re.compile(r"\d")
ESPECIAL = re.compile(r"[^A-Za-z0-9]")

# Nao e uma lista de 10 mil senhas: essas cobrem o que aparece em cadastro real
# no Brasil. Para producao, vale plugar o zxcvbn ou a lista do HIBP.
COMUNS = {
    "123456789", "1234567890", "12345678", "senha123", "senha@123",
    "password", "password1", "password123", "qwerty123", "abc12345",
    "admin123", "brasil123", "mudar123", "trocar123", "acesso123",
    "1q2w3e4r", "1qaz2wsx", "iloveyou", "corinthians", "flamengo",
}

SEQUENCIAS = ("0123456789", "abcdefghijklmnopqrstuvwxyz", "qwertyuiop", "asdfghjkl", "zxcvbnm")


@dataclass
class ResultadoSenha:
    valida: bool
    erros: list[str] = field(default_factory=list)
    requisitos: dict[str, bool] = field(default_factory=dict)
    forca: int = 0  # 0 a 4, para a barrinha na tela


class SenhaFraca(ValueError):
    def __init__(self, resultado: ResultadoSenha):
        self.resultado = resultado
        super().__init__(" ".join(resultado.erros))


def _normalizar(texto: str) -> str:
    """Remove acentos e baixa a caixa, para comparar 'José' com 'jose'."""
    sem_acento = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in sem_acento if not unicodedata.combining(c)).lower()


def _tem_sequencia(senha: str, tamanho: int = 4) -> bool:
    baixa = senha.lower()
    for serie in SEQUENCIAS:
        for i in range(len(serie) - tamanho + 1):
            trecho = serie[i : i + tamanho]
            if trecho in baixa or trecho[::-1] in baixa:
                return True
    return False


def _tem_repeticao(senha: str) -> bool:
    return re.search(r"(.)\1{" + str(MAX_REPETIDOS) + r",}", senha) is not None


MIN_TRECHO_COMUM = 5


def _maior_trecho_comum(a: str, b: str) -> int:
    """Tamanho do maior pedaco identico entre as duas strings."""
    if not a or not b:
        return 0
    anterior = [0] * (len(b) + 1)
    melhor = 0
    for i in range(1, len(a) + 1):
        atual = [0] * (len(b) + 1)
        for j in range(1, len(b) + 1):
            if a[i - 1] == b[j - 1]:
                atual[j] = anterior[j - 1] + 1
                melhor = max(melhor, atual[j])
        anterior = atual
    return melhor


def _fragmentos_do_contexto(contexto: dict[str, str | None]) -> list[str]:
    """Pedacos que nao podem aparecer dentro da senha."""
    fragmentos: list[str] = []
    for chave, valor in contexto.items():
        if not valor:
            continue
        normalizado = _normalizar(valor)
        if chave == "email":
            normalizado = normalizado.split("@")[0]
        if chave == "cnpj":
            digitos = re.sub(r"\D", "", valor)
            # Raiz do CNPJ (8 primeiros) é o que a pessoa decora.
            if len(digitos) >= 8:
                fragmentos.append(digitos[:8])
            continue
        # Palavras curtas demais dariam falso positivo ("A", "de").
        fragmentos.extend(p for p in re.split(r"[^a-z0-9]+", normalizado) if len(p) >= 4)
    return fragmentos


def avaliar(senha: str, contexto: dict[str, str | None] | None = None) -> ResultadoSenha:
    """
    Avalia a senha e devolve requisitos item a item, para a tela mostrar a
    checklist em vez de uma mensagem generica de "senha fraca".
    """
    senha = senha or ""
    contexto = contexto or {}

    requisitos = {
        "tamanho": len(senha) >= TAMANHO_MINIMO,
        "minuscula": bool(MINUSCULA.search(senha)),
        "maiuscula": bool(MAIUSCULA.search(senha)),
        "numero": bool(DIGITO.search(senha)),
        "especial": bool(ESPECIAL.search(senha)),
    }

    erros: list[str] = []
    if not requisitos["tamanho"]:
        erros.append(f"Use pelo menos {TAMANHO_MINIMO} caracteres.")
    if not requisitos["minuscula"]:
        erros.append("Inclua ao menos uma letra minuscula.")
    if not requisitos["maiuscula"]:
        erros.append("Inclua ao menos uma letra maiuscula.")
    if not requisitos["numero"]:
        erros.append("Inclua ao menos um numero.")
    if not requisitos["especial"]:
        erros.append("Inclua ao menos um caractere especial (!@#$%&*...).")

    if len(senha) > TAMANHO_MAXIMO:
        erros.append(f"A senha passa de {TAMANHO_MAXIMO} caracteres.")

    baixa = _normalizar(senha)

    sem_comum = not any(comum in baixa for comum in COMUNS)
    if not sem_comum:
        erros.append("Esta senha contem uma sequencia muito comum. Escolha outra.")

    sem_sequencia = not _tem_sequencia(senha)
    if not sem_sequencia:
        erros.append("Evite sequencias como '1234' ou 'abcd'.")

    sem_repeticao = not _tem_repeticao(senha)
    if not sem_repeticao:
        erros.append("Evite repetir o mesmo caractere varias vezes seguidas.")

    # Compara por MAIOR TRECHO COMUM, nao por "fragmento dentro da senha".
    # "giovannasouzagomes" nao cabe dentro de "Giovanna@2026", mas as duas
    # compartilham "giovanna" — e e exatamente esse o palpite de um atacante.
    fragmentos = _fragmentos_do_contexto(contexto)
    sem_contexto = all(
        _maior_trecho_comum(baixa, f) < MIN_TRECHO_COMUM for f in fragmentos
    )
    if not sem_contexto:
        erros.append("A senha nao pode conter seu e-mail, o nome da loja ou o CNPJ.")

    requisitos["sem_padrao_obvio"] = sem_comum and sem_sequencia and sem_repeticao
    requisitos["sem_dados_pessoais"] = sem_contexto

    return ResultadoSenha(
        valida=not erros,
        erros=erros,
        requisitos=requisitos,
        forca=_forca(senha, requisitos),
    )


def _forca(senha: str, requisitos: dict[str, bool]) -> int:
    """0 a 4. Serve para a barrinha, nao para aprovar ou reprovar."""
    if not senha:
        return 0
    pontos = sum(1 for v in requisitos.values() if v)
    if len(senha) >= 16:
        pontos += 2
    elif len(senha) >= 12:
        pontos += 1
    variedade = len({c for c in senha})
    if variedade >= 10:
        pontos += 1
    return max(0, min(4, pontos - 3))


def validar(senha: str, contexto: dict[str, str | None] | None = None) -> str:
    """Levanta SenhaFraca se nao passar. Devolve a senha se passar."""
    resultado = avaliar(senha, contexto)
    if not resultado.valida:
        raise SenhaFraca(resultado)
    return senha
