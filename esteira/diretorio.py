"""Cliente MCP do diretório da Nimbus — único jeito permitido de consultar
times, cargos, níveis e colaboradores (nunca ler `dados/diretorio.json`)."""

import json
from typing import Any

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from esteira.config import URL_MCP_DIRETORIO


async def _chamar_ferramenta(nome: str, argumentos: dict[str, Any]) -> dict[str, Any]:
    async with streamable_http_client(URL_MCP_DIRETORIO) as (leitura, escrita, _):
        async with ClientSession(leitura, escrita) as session:
            await session.initialize()
            resultado = await session.call_tool(nome, argumentos)
            if resultado.structuredContent is not None:
                return resultado.structuredContent
            texto = resultado.content[0].text
            return json.loads(texto)


async def listar_times() -> list[dict]:
    resposta = await _chamar_ferramenta("listar_times", {})
    return resposta["times"]


async def consultar_time(nome_ou_id: str) -> dict | None:
    resposta = await _chamar_ferramenta("consultar_time", {"nome_ou_id": nome_ou_id})
    if not resposta.get("encontrado"):
        return None
    return resposta


async def listar_cargos() -> dict:
    return await _chamar_ferramenta("listar_cargos", {})


async def consultar_colaborador(nome_ou_email: str) -> dict | None:
    resposta = await _chamar_ferramenta("consultar_colaborador", {"nome_ou_email": nome_ou_email})
    if not resposta.get("encontrado"):
        return None
    return resposta


async def gestor_do_time(time_id: str) -> dict | None:
    time = await consultar_time(time_id)
    if time is None:
        return None
    gestor = time["gestor"]
    return {"nome": gestor["nome"], "email": gestor["email"]}
