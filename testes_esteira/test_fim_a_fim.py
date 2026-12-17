import httpx
import pytest

from esteira.config import URL_SISTEMAS

pytestmark = pytest.mark.integration

BASE = "http://localhost:8000"


async def admin_configurar_falhas(corpo: dict) -> None:
    async with httpx.AsyncClient() as cliente:
        resposta = await cliente.post(f"{URL_SISTEMAS}/admin/falhas", json=corpo, timeout=10)
    resposta.raise_for_status()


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


async def test_admissao_conclui_sob_falhas_sem_duplicar(nimbus_sistemas, nimbus_diretorio, cliente_api):
    await admin_configurar_falhas(
        {"chat": {"modo": "indisponivel", "vezes": 3}, "nuvem": {"modo": "grava_e_falha", "vezes": 1}}
    )
    resposta = cliente_api.post(
        "/pedidos", json={"texto": "Admissão da Renata Duarte, analista de produto júnior no time de Pagamentos."}
    )
    pedido = resposta.json()
    assert pedido["situacao"] == "concluido"

    registro = await obter_registro()
    assert not any(c["efeito"] == "duplicado" for c in registro)

    estado = await obter_estado("renata.duarte@nimbus.dev")
    assert all(c["registros"] == 1 for c in estado["canais"])
    assert all(p["atribuicoes"] == 1 for p in estado["papeis_nuvem"])


def test_pendencia_sobrevive_a_reinicio_do_processo(servidor_api_subprocesso):
    resposta = httpx.post(
        f"{BASE}/pedidos",
        json={"texto": "Admissão do Tiago Prado, engenheiro de software sênior no time de Plataforma."},
        timeout=60,
    )
    pedido_id = resposta.json()["pedido_id"]
    assert resposta.json()["pendencia"]["tipo"] == "aprovacao"

    trilha_antes = httpx.get(f"{BASE}/pedidos/{pedido_id}/trilha", timeout=10).json()
    assert any(item["etapa"] == "pedido_extraido" for item in trilha_antes)

    servidor_api_subprocesso.reiniciar()

    pedido = httpx.get(f"{BASE}/pedidos/{pedido_id}", timeout=10).json()
    assert pedido["pendencia"]["tipo"] == "aprovacao"
    pendencia_id = pedido["pendencia"]["id"]

    trilha_apos_restart = httpx.get(f"{BASE}/pedidos/{pedido_id}/trilha", timeout=10).json()
    assert any(item["etapa"] == "pedido_extraido" for item in trilha_apos_restart)

    primeira = httpx.post(
        f"{BASE}/pedidos/{pedido_id}/respostas",
        json={"pendencia_id": pendencia_id, "resposta": {"aprovado": True}},
        timeout=60,
    )
    assert primeira.status_code == 200
    assert primeira.json()["situacao"] == "concluido"

    segunda = httpx.post(
        f"{BASE}/pedidos/{pedido_id}/respostas",
        json={"pendencia_id": pendencia_id, "resposta": {"aprovado": True}},
        timeout=10,
    )
    assert segunda.status_code == 409

    trilha_final = httpx.get(f"{BASE}/pedidos/{pedido_id}/trilha", timeout=10).json()
    etapas_finais = [item["etapa"] for item in trilha_final]
    assert "decisao_gestor" in etapas_finais
    assert "chamada_sistema" in etapas_finais
