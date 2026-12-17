"""Cliente do chat: duplica sem `Idempotency-Key`, então usamos uma chave
estável por (pedido, canal, email) entre tentativas."""

import hashlib

import httpx

from esteira.config import URL_SISTEMAS
from esteira.sistemas.cliente import Efeito, chamar_idempotente


def chave_idempotencia(pedido_id: str, canal: str, email: str) -> str:
    bruto = f"{pedido_id}|{canal}|{email}".encode()
    return hashlib.sha256(bruto).hexdigest()


async def adicionar_membro(canal: str, email: str, chave_idempotencia: str) -> Efeito:
    async with httpx.AsyncClient() as cliente:
        resposta = await chamar_idempotente(
            lambda: cliente.post(
                f"{URL_SISTEMAS}/chat/canais/{canal}/membros",
                json={"email": email},
                headers={"Idempotency-Key": chave_idempotencia},
                timeout=10,
            )
        )
    if resposta.status_code == 201:
        return "criado"
    if resposta.status_code == 200:
        return "ja_existia"
    resposta.raise_for_status()
    raise RuntimeError(f"resposta inesperada ao adicionar membro no chat: {resposta.status_code}")


async def remover_membro(canal: str, email: str) -> Efeito:
    async with httpx.AsyncClient() as cliente:
        resposta = await chamar_idempotente(
            lambda: cliente.delete(f"{URL_SISTEMAS}/chat/canais/{canal}/membros/{email}", timeout=10)
        )
    if resposta.status_code == 204:
        return "removido"
    resposta.raise_for_status()
    raise RuntimeError(f"resposta inesperada ao remover membro do chat: {resposta.status_code}")


async def listar_membros(canal: str) -> list[dict]:
    async with httpx.AsyncClient() as cliente:
        resposta = await cliente.get(f"{URL_SISTEMAS}/chat/canais/{canal}/membros", timeout=10)
    resposta.raise_for_status()
    return resposta.json()["registros"]
