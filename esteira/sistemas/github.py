"""Cliente do GitHub interno: `PUT` é idempotente por natureza."""

import httpx

from esteira.config import URL_SISTEMAS
from esteira.sistemas.cliente import Efeito, chamar_idempotente


async def adicionar_membro(time: str, email: str) -> Efeito:
    async with httpx.AsyncClient() as cliente:
        resposta = await chamar_idempotente(
            lambda: cliente.put(f"{URL_SISTEMAS}/github/times/{time}/membros/{email}", timeout=10)
        )
    resposta.raise_for_status()
    return "ja_existia" if resposta.json()["ja_era_membro"] else "criado"


async def remover_membro(time: str, email: str) -> Efeito:
    async with httpx.AsyncClient() as cliente:
        resposta = await chamar_idempotente(
            lambda: cliente.delete(f"{URL_SISTEMAS}/github/times/{time}/membros/{email}", timeout=10)
        )
    if resposta.status_code == 204:
        return "removido"
    resposta.raise_for_status()
    raise RuntimeError(f"resposta inesperada ao remover membro github: {resposta.status_code}")


async def listar_membros(time: str) -> list[str]:
    async with httpx.AsyncClient() as cliente:
        resposta = await cliente.get(f"{URL_SISTEMAS}/github/times/{time}/membros", timeout=10)
    resposta.raise_for_status()
    return resposta.json()["membros"]
