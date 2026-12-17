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


def test_pendencia_publica_esconde_campos_internos(db_pedidos):
    pedidos.criar_pedido("p5", "s5")
    pedidos.abrir_pendencia(
        "p5",
        {
            "id": "q1",
            "tipo": "aprovacao",
            "mensagem": "...",
            "gestor": {"nome": "Sofia Arantes"},
            "_interrupt_id": "abc-123",
            "_email": "beatriz.nunes@nimbus.dev",
        },
    )
    pendencia_publica = pedidos.obter_pedido("p5")["pendencia"]
    assert pendencia_publica["gestor"] == {"nome": "Sofia Arantes"}
    assert "_interrupt_id" not in pendencia_publica
    assert "_email" not in pendencia_publica

    pendencia_interna = pedidos.obter_pendencia_interna("p5", "q1")
    assert pendencia_interna["_interrupt_id"] == "abc-123"
    assert pendencia_interna["_email"] == "beatriz.nunes@nimbus.dev"
    assert pendencia_interna["gestor"] == {"nome": "Sofia Arantes"}


def test_obter_pendencia_interna_inexistente_retorna_none(db_pedidos):
    pedidos.criar_pedido("p6", "s6")
    assert pedidos.obter_pendencia_interna("p6", "nao-existe") is None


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
