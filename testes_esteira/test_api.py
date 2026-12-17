import pytest
from fastapi.testclient import TestClient

from esteira.persistencia import pedidos, trilha

pytestmark = pytest.mark.integration


@pytest.fixture
def cliente_api(nimbus_sistemas, nimbus_diretorio, tmp_path, monkeypatch):
    from esteira import config

    monkeypatch.setattr(config, "CAMINHO_DB", tmp_path / "sessao.db")
    pedidos.inicializar(tmp_path / "pedidos.db")
    trilha.inicializar(tmp_path / "trilha.db")

    import esteira.api as api_module

    api_module._servico_sessao = None

    return TestClient(api_module.app)


@pytest.fixture
def pedido_aguardando(cliente_api) -> str:
    resposta = cliente_api.post(
        "/pedidos", json={"texto": "Admissão do Rodrigo Salles como analista de produto pleno, começa semana que vem"}
    )
    corpo = resposta.json()
    assert corpo["situacao"] == "aguardando_resposta"
    return corpo["pedido_id"]


@pytest.fixture
def pedido_aguardando_pendencia(cliente_api) -> tuple[str, str]:
    resposta = cliente_api.post(
        "/pedidos",
        json={"texto": "Admissão da Beatriz Nunes, engenheira de software sênior no time de Plataforma, entra dia 01/04."},
    )
    corpo = resposta.json()
    assert corpo["situacao"] == "aguardando_resposta"
    assert corpo["pendencia"]["tipo"] == "aprovacao"
    return corpo["pedido_id"], corpo["pendencia"]["id"]


def test_get_pedido_inexistente_e_404(cliente_api):
    resposta = cliente_api.get("/pedidos/nao-existe")
    assert resposta.status_code == 404


def test_trilha_de_pedido_inexistente_e_404(cliente_api):
    assert cliente_api.get("/pedidos/nao-existe/trilha").status_code == 404


def test_responder_pendencia_com_id_errado_e_409(cliente_api, pedido_aguardando):
    resposta = cliente_api.post(
        f"/pedidos/{pedido_aguardando}/respostas", json={"pendencia_id": "errado", "resposta": {"texto": "x"}}
    )
    assert resposta.status_code == 409


def test_responder_pendencia_duas_vezes_e_409_na_segunda(cliente_api, pedido_aguardando_pendencia):
    pedido_id, pendencia_id = pedido_aguardando_pendencia
    primeira = cliente_api.post(
        f"/pedidos/{pedido_id}/respostas", json={"pendencia_id": pendencia_id, "resposta": {"aprovado": True}}
    )
    assert primeira.status_code == 200
    assert primeira.json()["situacao"] == "concluido"

    segunda = cliente_api.post(
        f"/pedidos/{pedido_id}/respostas", json={"pendencia_id": pendencia_id, "resposta": {"aprovado": True}}
    )
    assert segunda.status_code == 409


def test_post_pedidos_devolve_201_com_cinco_campos(cliente_api):
    resposta = cliente_api.post(
        "/pedidos", json={"texto": "Admissão do Rodrigo Salles como analista de produto pleno, começa semana que vem"}
    )
    assert resposta.status_code == 201
    corpo = resposta.json()
    assert set(corpo) == {"pedido_id", "situacao", "pendencia", "pedido", "acessos"}


def test_pedido_completo_conclui_sem_pendencia(cliente_api):
    resposta = cliente_api.post(
        "/pedidos",
        json={"texto": "Admissão da Carla Mendes, engenheira de software plena no time de Risco, início em 10/03."},
    )
    corpo = resposta.json()
    assert corpo["situacao"] == "concluido"
    assert corpo["pendencia"] is None
    assert corpo["pedido"]["time"] == "risco"


def test_dado_faltante_e_depois_resposta_correta_conclui(cliente_api, pedido_aguardando):
    pedido_id = pedido_aguardando
    pendencia_id = cliente_api.get(f"/pedidos/{pedido_id}").json()["pendencia"]["id"]

    resposta_errada = cliente_api.post(
        f"/pedidos/{pedido_id}/respostas",
        json={"pendencia_id": pendencia_id, "resposta": {"texto": "É do time Jurídico"}},
    )
    assert resposta_errada.json()["situacao"] == "aguardando_resposta"

    nova_pendencia_id = resposta_errada.json()["pendencia"]["id"]
    resposta_certa = cliente_api.post(
        f"/pedidos/{pedido_id}/respostas",
        json={"pendencia_id": nova_pendencia_id, "resposta": {"texto": "É do time de Dados"}},
    )
    assert resposta_certa.json()["situacao"] == "concluido"
    assert resposta_certa.json()["pedido"]["time"] == "dados"


def test_trilha_traz_pedido_extraido_e_chamadas(cliente_api):
    resposta = cliente_api.post(
        "/pedidos",
        json={"texto": "Admissão da Carla Mendes, engenheira de software plena no time de Risco, início em 10/03."},
    )
    pedido_id = resposta.json()["pedido_id"]
    etapas = [item["etapa"] for item in cliente_api.get(f"/pedidos/{pedido_id}/trilha").json()]
    assert "pedido_extraido" in etapas
    assert "chamada_sistema" in etapas
