import pytest

from esteira.persistencia import pedidos, trilha


@pytest.fixture
def db_pedidos(tmp_path):
    pedidos.inicializar(tmp_path / "pedidos.db")
    yield


def test_criar_e_consultar_pedido(db_pedidos):
    pedidos.criar_pedido("p1", "s1")
    pedidos.atualizar_situacao("p1", "aguardando_resposta", None, None)
    pedidos.abrir_pendencia("p1", {"id": "q1", "tipo": "dado_faltante", "mensagem": "Qual é o time?"})
    pedido = pedidos.obter_pedido("p1")
    assert pedido["situacao"] == "aguardando_resposta"
    assert pedido["pendencia"]["id"] == "q1"


def test_responder_pendencia_inexistente_retorna_false(db_pedidos):
    pedidos.criar_pedido("p2", "s2")
    assert pedidos.responder_pendencia("p2", "nao-existe") is False


def test_responder_pendencia_duas_vezes_retorna_false_na_segunda(db_pedidos):
    pedidos.criar_pedido("p3", "s3")
    pedidos.abrir_pendencia("p3", {"id": "q1", "tipo": "aprovacao", "mensagem": "..."})
    assert pedidos.responder_pendencia("p3", "q1") is True
    assert pedidos.responder_pendencia("p3", "q1") is False


def test_obter_pedido_inexistente_retorna_none(db_pedidos):
    assert pedidos.obter_pedido("nao-existe") is None


def test_pedido_sobrevive_a_reabertura_da_conexao(tmp_path):
    caminho = tmp_path / "esteira.db"
    pedidos.inicializar(caminho)
    pedidos.criar_pedido("p4", "s4")
    pedidos.abrir_pendencia("p4", {"id": "q1", "tipo": "aprovacao", "mensagem": "..."})
    pedidos.reconectar(caminho)
    assert pedidos.obter_pedido("p4")["pendencia"]["id"] == "q1"


def test_trilha_mantem_ordem_e_sobrevive_a_reconexao(tmp_path):
    caminho = tmp_path / "esteira.db"
    trilha.inicializar(caminho)
    trilha.registrar("p1", "pedido_extraido", {"pessoa": "Carla Mendes"})
    trilha.registrar("p1", "chamada_sistema", {"sistema": "email", "efeito": "criado"})
    trilha.reconectar(caminho)
    itens = trilha.listar("p1")
    assert [e["etapa"] for e in itens] == ["pedido_extraido", "chamada_sistema"]


async def test_criar_servico_sessao_cria_e_recarrega_sessao(tmp_path, monkeypatch):
    from esteira import config
    from esteira.persistencia import sessoes

    monkeypatch.setattr(config, "CAMINHO_DB", tmp_path / "sessao.db")
    servico = sessoes.criar_servico_sessao()
    sessao = await servico.create_session(app_name="esteira", user_id="u1")
    recarregada = await servico.get_session(app_name="esteira", user_id="u1", session_id=sessao.id)
    assert recarregada.id == sessao.id
