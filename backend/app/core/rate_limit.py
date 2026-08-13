"""
Limite de tentativas por IP e por alvo.

POR QUE ISTO É NECESSÁRIO

Sem limite, três coisas ficam abertas:

1. Força bruta de senha no painel. Argon2 torna cada tentativa cara para o
   servidor, não para o atacante — com paralelismo ele testa milhares.

2. Adivinhação do código do cliente. São 8 dígitos: 10^8 combinações parecem
   muitas, mas com uma janela de 90 segundos e milhares de tentativas por
   segundo, a chance deixa de ser desprezível. O limite é o que mantém o
   espaço de busca fora de alcance.

3. Enumeração de clientes. O login do cliente não tem senha (ainda); sem
   limite, dá para varrer faixas de telefone descobrindo quem é cliente de
   qual loja.

IMPLEMENTAÇÃO

Contadores em memória, com janela deslizante. Isso vale para UM processo: com
vários workers cada um tem seu contador, e o limite efetivo multiplica pelo
número de workers. É suficiente para começar e para instalações pequenas; ao
escalar horizontalmente, troque o `_ARMAZEM` por Redis — a interface aqui já
está isolada para isso.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque
from dataclasses import dataclass

from fastapi import Request

from app.core.exceptions import TooManyRequests


@dataclass(frozen=True)
class Limite:
    tentativas: int
    janela_segundos: int
    mensagem: str


# Quem é limitado, e quanto.
LIMITES: dict[str, Limite] = {
    "login_painel": Limite(
        tentativas=10,
        janela_segundos=300,
        mensagem="Muitas tentativas de login. Espere alguns minutos.",
    ),
    "login_cliente": Limite(
        tentativas=10,
        janela_segundos=300,
        mensagem="Muitas tentativas. Espere alguns minutos.",
    ),
    "cadastro": Limite(
        tentativas=5,
        janela_segundos=3600,
        mensagem="Muitos cadastros a partir deste endereço. Tente mais tarde.",
    ),
    "consulta_cnpj": Limite(
        tentativas=30,
        janela_segundos=300,
        mensagem="Muitas consultas de CNPJ. Espere um momento.",
    ),
    # O mais importante: é o que impede adivinhar o código de 8 dígitos.
    "carimbo": Limite(
        tentativas=20,
        janela_segundos=60,
        mensagem="Muitas tentativas de carimbo. Espere um momento.",
    ),
    "adesao": Limite(
        tentativas=20,
        janela_segundos=300,
        mensagem="Muitas tentativas. Espere um momento.",
    ),
}

_ARMAZEM: dict[str, deque[float]] = defaultdict(deque)
_ULTIMA_LIMPEZA = 0.0
_INTERVALO_LIMPEZA = 300


def ip_do_pedido(request: Request) -> str:
    """
    IP de origem.

    Atrás de proxy reverso, o IP direto é o do proxy — todos os clientes
    viriam como um só e o limite bloquearia todo mundo junto. Por isso lemos
    X-Forwarded-For quando existe. CUIDADO: só confie nesse cabeçalho se o
    proxy à sua frente o reescreve; se não, qualquer um pode forjá-lo e
    escapar do limite.
    """
    encaminhado = request.headers.get("x-forwarded-for")
    if encaminhado:
        return encaminhado.split(",")[0].strip()
    return request.client.host if request.client else "desconhecido"


def _limpar_antigos(agora: float) -> None:
    """Remove chaves ociosas, para a memória não crescer sem parar."""
    global _ULTIMA_LIMPEZA
    if agora - _ULTIMA_LIMPEZA < _INTERVALO_LIMPEZA:
        return
    _ULTIMA_LIMPEZA = agora
    limite_maximo = max(l.janela_segundos for l in LIMITES.values())
    vazias = [
        chave
        for chave, marcas in _ARMAZEM.items()
        if not marcas or agora - marcas[-1] > limite_maximo
    ]
    for chave in vazias:
        _ARMAZEM.pop(chave, None)


def verificar(nome: str, identificador: str) -> None:
    """
    Registra uma tentativa e levanta TooManyRequests se passar do limite.

    `identificador` normalmente é o IP, mas pode ser mais específico: no login
    usamos IP + e-mail, para que um atacante batendo em muitas contas do mesmo
    IP não escape do limite ao variar o e-mail.
    """
    limite = LIMITES[nome]
    agora = time.time()
    _limpar_antigos(agora)

    chave = f"{nome}:{identificador}"
    marcas = _ARMAZEM[chave]

    inicio_da_janela = agora - limite.janela_segundos
    while marcas and marcas[0] < inicio_da_janela:
        marcas.popleft()

    if len(marcas) >= limite.tentativas:
        espera = int(marcas[0] + limite.janela_segundos - agora) + 1
        raise TooManyRequests(f"{limite.mensagem} (aguarde ~{espera}s)")

    marcas.append(agora)


def limpar_tudo() -> None:
    """Usado nos testes."""
    _ARMAZEM.clear()


def sucesso(nome: str, identificador: str) -> None:
    """
    Zera o contador depois de uma tentativa BEM-SUCEDIDA.

    Sem isso, quem erra a senha duas vezes e acerta na terceira continua
    perto do limite e é bloqueado à toa mais tarde. O limite existe para
    conter ataque, não para punir quem esqueceu a senha.
    """
    _ARMAZEM.pop(f"{nome}:{identificador}", None)
