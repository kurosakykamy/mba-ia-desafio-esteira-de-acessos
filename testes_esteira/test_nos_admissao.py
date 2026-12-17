import json

import httpx

from esteira.config import URL_SISTEMAS
from esteira.fluxo.nos_admissao import (
    executar_admissao_fase1,
    executar_admissao_fase2,
    no_aprovacao,
    provisionar,
)
from esteira.politica import calcular_acessos, carregar_politica


async def obter_registro() -> list[dict]:
    async with httpx.AsyncClient() as cliente:
        resposta = await cliente.get(f"{URL_SISTEMAS}/admin/registro", timeout=10)
    resposta.raise_for_status()
    return resposta.json()


async def obter_estado(email: str) -> dict:
    async with httpx.AsyncClient() as cliente:
        resposta = await cliente.get(f"{URL_SISTEMAS}/admin/estado", params={"email": email}, timeout=10)
    resposta.raise_for_status()
    return resposta.json()


def ha_sobreposicao(intervalos: list[tuple[str, str, str]]) -> bool:
    for i, (sistema_a, inicio_a, fim_a) in enumerate(intervalos):
        for sistema_b, inicio_b, fim_b in intervalos[i + 1:]:
            if sistema_a == sistema_b:
                continue
            if inicio_a < fim_b and inicio_b < fim_a:
                return True
    return False


async def test_provisiona_quatro_sistemas_em_paralelo(nimbus_sistemas):
    acessos = calcular_acessos(carregar_politica(), "risco", "pleno")
    await provisionar("pedido-x", "carla.mendes@nimbus.dev", acessos)

    registro = await obter_registro()
    chamadas = [c for c in registro if c["corpo"] and "carla.mendes" in json.dumps(c["corpo"])]
    sistemas_distintos = {c["sistema"] for c in chamadas}
    assert len(sistemas_distintos) >= 2

    intervalos = [(c["sistema"], c["inicio"], c["fim"]) for c in chamadas]
    assert ha_sobreposicao(intervalos)


async def test_no_aprovacao_nomeia_gestor(nimbus_diretorio):
    sensiveis = {"times_github": ["infraestrutura"], "canais": [], "papeis_nuvem": ["deploy-producao"], "email": False}
    pedido_input = await no_aprovacao("plataforma", sensiveis)
    assert pedido_input.payload["gestor"]["nome"] == "Sofia Arantes"
    assert "infraestrutura" in str(pedido_input.payload["acessos_sensiveis"])


async def test_fase1_cria_nao_sensiveis_e_detecta_sensivel(nimbus_sistemas, nimbus_diretorio):
    resultado = await executar_admissao_fase1(
        "pedido-y", "Beatriz Nunes", "plataforma", "engenheiro-de-software", "senior"
    )
    assert resultado.tem_sensivel is True
    assert resultado.email == "beatriz.nunes@nimbus.dev"

    estado = await obter_estado("beatriz.nunes@nimbus.dev")
    assert "plataforma" in estado["times_github"]
    assert "infraestrutura" not in estado["times_github"]
    assert not any(p["papel"] == "deploy-producao" for p in estado["papeis_nuvem"])


async def test_admissao_com_recusa_nao_cria_sensiveis(nimbus_sistemas, nimbus_diretorio):
    resultado = await executar_admissao_fase1(
        "pedido-y", "Beatriz Nunes", "plataforma", "engenheiro-de-software", "senior"
    )
    criados_sensiveis = await executar_admissao_fase2("pedido-y", resultado.email, resultado.sensiveis, aprovado=False)
    assert criados_sensiveis == []

    estado = await obter_estado("beatriz.nunes@nimbus.dev")
    assert "infraestrutura" not in estado["times_github"]
    assert not any(p["papel"] == "deploy-producao" for p in estado["papeis_nuvem"])


async def test_admissao_com_aprovacao_cria_sensiveis(nimbus_sistemas, nimbus_diretorio):
    resultado = await executar_admissao_fase1(
        "pedido-y", "Beatriz Nunes", "plataforma", "engenheiro-de-software", "senior"
    )
    criados_sensiveis = await executar_admissao_fase2("pedido-y", resultado.email, resultado.sensiveis, aprovado=True)
    assert len(criados_sensiveis) == 2

    estado = await obter_estado("beatriz.nunes@nimbus.dev")
    assert "infraestrutura" in estado["times_github"]
    assert any(p["papel"] == "deploy-producao" for p in estado["papeis_nuvem"])
