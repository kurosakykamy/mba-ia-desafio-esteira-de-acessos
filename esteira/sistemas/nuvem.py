"""Cliente da nuvem: `POST` sempre cria uma atribuição nova e não tem chave
de idempotência. A única defesa contra duplicata é checar o estado atual via
`GET` antes de cada tentativa de escrita — inclusive depois de um `504` do
modo `grava_e_falha`, que já aplicou o efeito antes de responder erro."""

import httpx

from esteira.config import URL_SISTEMAS
from esteira.sistemas.cliente import Efeito, chamar_com_retry, chamar_idempotente

TENTATIVAS_ATRIBUIR = 3


async def listar_papeis(email: str) -> list[dict]:
    async with httpx.AsyncClient() as cliente:
        resposta = await cliente.get(f"{URL_SISTEMAS}/nuvem/papeis", params={"email": email}, timeout=10)
    resposta.raise_for_status()
    return resposta.json()["atribuicoes"]


async def atribuir_papel(email: str, papel: str) -> Efeito:
    for _ in range(TENTATIVAS_ATRIBUIR):
        papeis = await listar_papeis(email)
        if any(p["papel"] == papel for p in papeis):
            return "ja_existia"

        async with httpx.AsyncClient() as cliente:
            resposta = await chamar_com_retry(
                lambda: cliente.post(f"{URL_SISTEMAS}/nuvem/papeis", json={"email": email, "papel": papel}, timeout=10)
            )

        if resposta.status_code == 201:
            return "criado"

        if resposta.status_code == 504:
            # grava_e_falha: o efeito pode ter sido aplicado mesmo com erro.
            # Nunca reenviar o POST às cegas — reconferir pelo GET primeiro.
            papeis_apos_falha = await listar_papeis(email)
            if any(p["papel"] == papel for p in papeis_apos_falha):
                return "criado"
            continue

        resposta.raise_for_status()
        raise RuntimeError(f"resposta inesperada ao atribuir papel na nuvem: {resposta.status_code}")

    raise RuntimeError(f"não foi possível atribuir o papel {papel} a {email} após {TENTATIVAS_ATRIBUIR} tentativas")


async def remover_atribuicoes(email: str, papel: str) -> Efeito:
    papeis = await listar_papeis(email)
    alvos = [p for p in papeis if p["papel"] == papel]
    if not alvos:
        return "nao_encontrado"

    async with httpx.AsyncClient() as cliente:
        for atribuicao in alvos:
            id_atribuicao = atribuicao["id"]
            resposta = await chamar_idempotente(
                lambda id_atribuicao=id_atribuicao: cliente.delete(
                    f"{URL_SISTEMAS}/nuvem/papeis/{id_atribuicao}", timeout=10
                )
            )
            if resposta.status_code not in (204, 404):
                resposta.raise_for_status()
    return "removido"
