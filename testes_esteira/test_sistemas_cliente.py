import httpx

from esteira.config import URL_SISTEMAS
from esteira.sistemas import chat, email, github, nuvem


async def admin_configurar_falhas(corpo: dict) -> None:
    async with httpx.AsyncClient() as cliente:
        resposta = await cliente.post(f"{URL_SISTEMAS}/admin/falhas", json=corpo, timeout=10)
    resposta.raise_for_status()


async def raw_post_nuvem(email_: str, papel: str) -> None:
    async with httpx.AsyncClient() as cliente:
        resposta = await cliente.post(f"{URL_SISTEMAS}/nuvem/papeis", json={"email": email_, "papel": papel}, timeout=10)
    resposta.raise_for_status()


async def obter_registro() -> list[dict]:
    async with httpx.AsyncClient() as cliente:
        resposta = await cliente.get(f"{URL_SISTEMAS}/admin/registro", timeout=10)
    resposta.raise_for_status()
    return resposta.json()


async def test_criar_conta_duas_vezes_e_idempotente(nimbus_sistemas):
    assert await email.criar_conta("carla.mendes@nimbus.dev") == "criado"
    assert await email.criar_conta("carla.mendes@nimbus.dev") == "ja_existia"


async def test_adicionar_membro_github_duas_vezes(nimbus_sistemas):
    assert await github.adicionar_membro("risco", "carla.mendes@nimbus.dev") == "criado"
    assert await github.adicionar_membro("risco", "carla.mendes@nimbus.dev") == "ja_existia"


async def test_chat_mesma_chave_nao_duplica(nimbus_sistemas):
    chave = chat.chave_idempotencia("pedido-1", "risco", "carla.mendes@nimbus.dev")
    assert await chat.adicionar_membro("risco", "carla.mendes@nimbus.dev", chave) == "criado"
    assert await chat.adicionar_membro("risco", "carla.mendes@nimbus.dev", chave) == "ja_existia"
    async with httpx.AsyncClient() as cliente:
        registros = (await cliente.get(f"{URL_SISTEMAS}/chat/canais/risco/membros", timeout=10)).json()["registros"]
    assert len(registros) == 1


async def test_nuvem_grava_e_falha_nao_duplica(nimbus_sistemas):
    await admin_configurar_falhas({"nuvem": {"modo": "grava_e_falha", "vezes": 1}})
    efeito = await nuvem.atribuir_papel("carla.mendes@nimbus.dev", "risco-leitura")
    assert efeito == "criado"
    papeis = await nuvem.listar_papeis("carla.mendes@nimbus.dev")
    assert len(papeis) == 1


async def test_remover_atribuicoes_remove_todas_ocorrencias(nimbus_sistemas):
    await raw_post_nuvem("carla.mendes@nimbus.dev", "risco-leitura")
    await raw_post_nuvem("carla.mendes@nimbus.dev", "risco-leitura")
    assert await nuvem.remover_atribuicoes("carla.mendes@nimbus.dev", "risco-leitura") == "removido"
    assert await nuvem.listar_papeis("carla.mendes@nimbus.dev") == []


async def test_nenhuma_chamada_deste_arquivo_tem_efeito_duplicado(nimbus_sistemas):
    await email.criar_conta("carla.mendes@nimbus.dev")
    await email.criar_conta("carla.mendes@nimbus.dev")
    await github.adicionar_membro("risco", "carla.mendes@nimbus.dev")
    await github.adicionar_membro("risco", "carla.mendes@nimbus.dev")
    chave = chat.chave_idempotencia("pedido-x", "risco", "carla.mendes@nimbus.dev")
    await chat.adicionar_membro("risco", "carla.mendes@nimbus.dev", chave)
    await chat.adicionar_membro("risco", "carla.mendes@nimbus.dev", chave)
    await nuvem.atribuir_papel("carla.mendes@nimbus.dev", "risco-leitura")

    registro = await obter_registro()
    assert not any(chamada["efeito"] == "duplicado" for chamada in registro)
