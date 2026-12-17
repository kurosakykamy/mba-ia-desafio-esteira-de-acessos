"""Cliente do sistema de e-mail: `POST` recusa duplicado com 409 (sucesso)."""

import httpx

from esteira.config import URL_SISTEMAS
from esteira.sistemas.cliente import Efeito, chamar_idempotente


async def criar_conta(email: str) -> Efeito:
    async with httpx.AsyncClient() as cliente:
        resposta = await chamar_idempotente(
            lambda: cliente.post(f"{URL_SISTEMAS}/email/contas", json={"email": email}, timeout=10)
        )
    if resposta.status_code == 201:
        return "criado"
    if resposta.status_code == 409:
        return "ja_existia"
    resposta.raise_for_status()
    raise RuntimeError(f"resposta inesperada ao criar conta: {resposta.status_code}")


async def remover_conta(email: str) -> Efeito:
    async with httpx.AsyncClient() as cliente:
        resposta = await chamar_idempotente(
            lambda: cliente.delete(f"{URL_SISTEMAS}/email/contas/{email}", timeout=10)
        )
    if resposta.status_code == 204:
        return "removido"
    if resposta.status_code == 404:
        return "nao_encontrado"
    resposta.raise_for_status()
    raise RuntimeError(f"resposta inesperada ao remover conta: {resposta.status_code}")


async def listar_contas() -> list[str]:
    async with httpx.AsyncClient() as cliente:
        resposta = await cliente.get(f"{URL_SISTEMAS}/email/contas", timeout=10)
    resposta.raise_for_status()
    return resposta.json()["contas"]
