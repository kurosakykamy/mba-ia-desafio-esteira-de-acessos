"""Chamada HTTP com retentativa para os sistemas simulados da Nimbus.

Retenta apenas erro de rede/HTTP ou `503` (indisponível, sem efeito). Nunca
retenta `504` (o modo `grava_e_falha` já aplicou o efeito antes de responder
erro) nem qualquer resposta 2xx/409/404 — essas são terminais."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Literal

import httpx

Efeito = Literal["criado", "ja_existia", "removido", "nao_encontrado"]

ESPERA_INICIAL_S = 0.1
ESPERA_MAXIMA_S = 2.0


async def chamar_com_retry(
    fn: Callable[[], Awaitable[httpx.Response]], tentativas: int = 5
) -> httpx.Response:
    espera = ESPERA_INICIAL_S
    resposta: httpx.Response | None = None
    for tentativa in range(tentativas):
        ultima_tentativa = tentativa == tentativas - 1
        try:
            resposta = await fn()
        except httpx.HTTPError:
            if ultima_tentativa:
                raise
            await asyncio.sleep(espera)
            espera = min(espera * 2, ESPERA_MAXIMA_S)
            continue

        if resposta.status_code == 503 and not ultima_tentativa:
            await asyncio.sleep(espera)
            espera = min(espera * 2, ESPERA_MAXIMA_S)
            continue

        return resposta

    assert resposta is not None
    return resposta
