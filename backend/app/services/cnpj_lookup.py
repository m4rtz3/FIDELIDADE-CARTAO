"""
Consulta o CNPJ em fonte publica (BrasilAPI, que espelha a Receita Federal).

DECISAO DE PROJETO — o que fazer quando a API externa falha
    Bloquear cadastro quando a Receita esta fora do ar significa parar de
    vender por causa de um servico de terceiro. Liberar sem checar nenhuma vez
    significa aceitar CNPJ inventado que so passou nos digitos verificadores.

    O meio termo adotado:
      - DV invalido            -> bloqueia sempre (nao precisa de rede)
      - API responde "nao existe" -> bloqueia
      - API responde "baixada/inapta" -> bloqueia
      - API fora do ar / timeout  -> LIBERA, mas grava o tenant como nao
        verificado, para revisao posterior por um job ou pela operacao

    Assim o cadastro nunca trava por indisponibilidade, e nenhum CNPJ falso
    passa despercebido: ele fica marcado.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import Enum

import httpx

from app.core.cnpj import CnpjInvalido, limpar, validar
from app.core.config import get_settings

settings = get_settings()

URL = "https://brasilapi.com.br/api/cnpj/v1/{cnpj}"
TIMEOUT = httpx.Timeout(6.0, connect=3.0)

# Cache em memoria: a mesma pessoa costuma tentar o cadastro mais de uma vez, e
# o CNPJ e consultado no blur do campo E de novo no submit. Em producao com
# varios workers, troque por Redis.
_CACHE: dict[str, tuple[datetime, "ResultadoCnpj"]] = {}
_TTL_CACHE = timedelta(hours=24)
_MAX_CACHE = 5000


class SituacaoCnpj(str, Enum):
    ATIVA = "ativa"
    INAPTA = "inapta"
    BAIXADA = "baixada"
    SUSPENSA = "suspensa"
    NULA = "nula"
    DESCONHECIDA = "desconhecida"


class StatusConsulta(str, Enum):
    VERIFICADO = "verificado"        # existe e esta ativo
    NAO_ENCONTRADO = "nao_encontrado"
    IRREGULAR = "irregular"          # existe mas baixado/inapto/suspenso
    INDISPONIVEL = "indisponivel"    # API fora do ar; segue sem verificar


@dataclass(frozen=True)
class ResultadoCnpj:
    status: StatusConsulta
    cnpj: str
    razao_social: str | None = None
    nome_fantasia: str | None = None
    situacao: SituacaoCnpj = SituacaoCnpj.DESCONHECIDA
    municipio: str | None = None
    uf: str | None = None
    mensagem: str | None = None

    @property
    def verificado(self) -> bool:
        return self.status is StatusConsulta.VERIFICADO

    @property
    def bloqueia_cadastro(self) -> bool:
        return self.status in (
            StatusConsulta.NAO_ENCONTRADO,
            StatusConsulta.IRREGULAR,
        )


_SITUACOES = {
    "ATIVA": SituacaoCnpj.ATIVA,
    "INAPTA": SituacaoCnpj.INAPTA,
    "BAIXADA": SituacaoCnpj.BAIXADA,
    "SUSPENSA": SituacaoCnpj.SUSPENSA,
    "NULA": SituacaoCnpj.NULA,
}


def _do_cache(cnpj: str) -> ResultadoCnpj | None:
    entrada = _CACHE.get(cnpj)
    if entrada is None:
        return None
    gravado_em, resultado = entrada
    if datetime.now(UTC) - gravado_em > _TTL_CACHE:
        _CACHE.pop(cnpj, None)
        return None
    return resultado


def _guardar(cnpj: str, resultado: ResultadoCnpj) -> None:
    # Indisponibilidade nao entra em cache: a proxima tentativa deve consultar
    # de novo, senao um blip de rede deixaria o CNPJ sem verificar por 24h.
    if resultado.status is StatusConsulta.INDISPONIVEL:
        return
    if len(_CACHE) >= _MAX_CACHE:
        _CACHE.clear()
    _CACHE[cnpj] = (datetime.now(UTC), resultado)


async def consultar(cnpj: str, cliente: httpx.AsyncClient | None = None) -> ResultadoCnpj:
    """
    Consulta o CNPJ. Nunca levanta excecao de rede — devolve INDISPONIVEL.

    Levanta CnpjInvalido apenas se o CNPJ nao passar nos digitos verificadores,
    porque nesse caso nem faz sentido gastar uma chamada de rede.
    """
    limpo = validar(cnpj)  # falha rapido, sem rede

    # Flag de desenvolvimento: pula a rede mantendo a validacao de digitos.
    # Cai no mesmo caminho de "API fora do ar", entao o tenant fica marcado
    # como nao verificado — nada entra no banco fingindo estar conferido.
    #
    # `cliente is None` importa: quem passa um cliente explicito (os testes,
    # com MockTransport) esta dizendo que controla o transporte, e nesse caso
    # o flag nao deve curto-circuitar a chamada.
    if cliente is None and not settings.consultar_cnpj_online:
        return ResultadoCnpj(
            status=StatusConsulta.INDISPONIVEL,
            cnpj=limpo,
            mensagem="Consulta a Receita desativada neste ambiente.",
        )

    em_cache = _do_cache(limpo)
    if em_cache is not None:
        return em_cache

    proprio = cliente is None
    cliente = cliente or httpx.AsyncClient(timeout=TIMEOUT)
    try:
        resposta = await cliente.get(URL.format(cnpj=limpo))

        if resposta.status_code == 404:
            resultado = ResultadoCnpj(
                status=StatusConsulta.NAO_ENCONTRADO,
                cnpj=limpo,
                mensagem="CNPJ nao encontrado na base da Receita Federal.",
            )
        elif resposta.status_code == 429:
            resultado = ResultadoCnpj(
                status=StatusConsulta.INDISPONIVEL,
                cnpj=limpo,
                mensagem="Limite de consultas atingido. Tente de novo em instantes.",
            )
        elif resposta.status_code >= 400:
            resultado = ResultadoCnpj(
                status=StatusConsulta.INDISPONIVEL,
                cnpj=limpo,
                mensagem="Servico de consulta indisponivel no momento.",
            )
        else:
            resultado = _interpretar(limpo, resposta.json())

    except (httpx.HTTPError, ValueError, asyncio.TimeoutError):
        resultado = ResultadoCnpj(
            status=StatusConsulta.INDISPONIVEL,
            cnpj=limpo,
            mensagem="Nao foi possivel consultar a Receita agora.",
        )
    finally:
        if proprio:
            await cliente.aclose()

    _guardar(limpo, resultado)
    return resultado


def _interpretar(cnpj: str, dados: dict) -> ResultadoCnpj:
    descricao = (dados.get("descricao_situacao_cadastral") or "").upper().strip()
    situacao = _SITUACOES.get(descricao, SituacaoCnpj.DESCONHECIDA)

    comum = {
        "cnpj": cnpj,
        "razao_social": dados.get("razao_social") or None,
        "nome_fantasia": dados.get("nome_fantasia") or None,
        "situacao": situacao,
        "municipio": dados.get("municipio") or None,
        "uf": dados.get("uf") or None,
    }

    if situacao in (SituacaoCnpj.BAIXADA, SituacaoCnpj.NULA):
        return ResultadoCnpj(
            status=StatusConsulta.IRREGULAR,
            mensagem=f"Este CNPJ consta como {descricao.lower()} na Receita Federal.",
            **comum,
        )
    if situacao in (SituacaoCnpj.INAPTA, SituacaoCnpj.SUSPENSA):
        return ResultadoCnpj(
            status=StatusConsulta.IRREGULAR,
            mensagem=(
                f"Este CNPJ esta {descricao.lower()} na Receita Federal. "
                "Regularize a situacao para cadastrar a loja."
            ),
            **comum,
        )

    # ATIVA ou situacao que a API nao informou: aceita como verificado. Se a
    # API respondeu com os dados da empresa, o CNPJ existe.
    return ResultadoCnpj(status=StatusConsulta.VERIFICADO, **comum)


def limpar_cache() -> None:
    """Usado nos testes."""
    _CACHE.clear()
