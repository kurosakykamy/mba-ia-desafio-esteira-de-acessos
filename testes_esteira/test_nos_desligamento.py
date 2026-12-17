import httpx

from esteira.config import URL_SISTEMAS
from esteira.fluxo.nos_desligamento import executar_desligamento


async def admin_configurar_falhas(corpo: dict) -> None:
    async with httpx.AsyncClient() as cliente:
        resposta = await cliente.post(f"{URL_SISTEMAS}/admin/falhas", json=corpo, timeout=10)
    resposta.raise_for_status()


async def obter_estado(email: str) -> dict:
    async with httpx.AsyncClient() as cliente:
        resposta = await cliente.get(f"{URL_SISTEMAS}/admin/estado", params={"email": email}, timeout=10)
    resposta.raise_for_status()
    return resposta.json()


async def test_desligamento_remove_tudo_e_preserva_terceiros(nimbus_sistemas):
    await executar_desligamento("marcos.vieira@nimbus.dev")
    estado_marcos = await obter_estado("marcos.vieira@nimbus.dev")
    assert estado_marcos == {"email": False, "times_github": [], "canais": [], "papeis_nuvem": []}

    estado_priscila = await obter_estado("priscila.alencar@nimbus.dev")
    assert estado_priscila["email"] is True


async def test_desligamento_insiste_com_email_indisponivel(nimbus_sistemas):
    await admin_configurar_falhas({"email": {"modo": "indisponivel", "vezes": 2}})
    await executar_desligamento("priscila.alencar@nimbus.dev")
    assert (await obter_estado("priscila.alencar@nimbus.dev"))["email"] is False
