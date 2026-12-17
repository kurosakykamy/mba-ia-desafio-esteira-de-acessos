from esteira import diretorio
from esteira.esquemas import PedidoExtraido
from esteira.fluxo.nos_validacao import PrecisaPerguntar, Valido, validar

TIME_RISCO = {"id": "risco", "nome": "Risco", "gestor": {"id": "g2", "nome": "Otávio Lins", "email": "otavio.lins@nimbus.dev"}}
CARGOS_VALIDOS = {
    "cargos": [{"id": "engenheiro-de-software", "nome": "Engenheiro de software"}, {"id": "analista-de-produto", "nome": "Analista de produto"}],
    "niveis": ["junior", "pleno", "senior"],
}
COLABORADOR_INATIVO = {
    "id": "c9", "nome": "Alguem Desligado", "email": "alguem.desligado@nimbus.dev",
    "time": "dados", "cargo": "analista-de-produto", "nivel": "junior", "situacao": "desligado",
}


async def fake_retorna_none(nome_ou_id: str):
    return None


async def fake_retorna_dados(nome_ou_id: str):
    return TIME_RISCO


async def fake_listar_cargos():
    return CARGOS_VALIDOS


async def fake_retorna_inativo(nome_ou_email: str):
    return COLABORADOR_INATIVO


async def test_admissao_sem_time_pede_dado_faltante(monkeypatch):
    pedido = PedidoExtraido(tipo="admissao", pessoa="Rodrigo Salles", time=None, cargo="analista-de-produto", nivel="pleno")
    resultado = await validar(pedido)
    assert isinstance(resultado, PrecisaPerguntar)
    assert "time" in resultado.mensagem.lower()


async def test_admissao_com_time_inexistente_pede_de_novo(monkeypatch):
    monkeypatch.setattr(diretorio, "consultar_time", fake_retorna_none)
    pedido = PedidoExtraido(tipo="admissao", pessoa="Rodrigo Salles", time="Jurídico", cargo="analista-de-produto", nivel="pleno")
    resultado = await validar(pedido)
    assert isinstance(resultado, PrecisaPerguntar)


async def test_admissao_completa_e_valida(monkeypatch):
    monkeypatch.setattr(diretorio, "consultar_time", fake_retorna_dados)
    monkeypatch.setattr(diretorio, "listar_cargos", fake_listar_cargos)
    pedido = PedidoExtraido(tipo="admissao", pessoa="Carla Mendes", time="risco", cargo="engenheiro-de-software", nivel="pleno")
    resultado = await validar(pedido)
    assert isinstance(resultado, Valido)
    assert resultado.pedido.time == "risco"


async def test_admissao_com_cargo_pelo_nome_e_valida(monkeypatch):
    # Achado da revisão final: o diretório publica nome e id (consultar_time
    # já é tolerante a nome/acento), mas cargo/nível eram comparados só pelo
    # id exato — "Engenheiro de software" (o nome real, do jeito que o
    # próprio diretório o devolve) caía como PrecisaPerguntar.
    monkeypatch.setattr(diretorio, "consultar_time", fake_retorna_dados)
    monkeypatch.setattr(diretorio, "listar_cargos", fake_listar_cargos)
    pedido = PedidoExtraido(tipo="admissao", pessoa="Carla Mendes", time="risco", cargo="Engenheiro de Software", nivel="Pleno")
    resultado = await validar(pedido)
    assert isinstance(resultado, Valido)
    assert resultado.pedido.cargo == "engenheiro-de-software"
    assert resultado.pedido.nivel == "pleno"


async def test_admissao_com_cargo_inexistente_pede_de_novo(monkeypatch):
    monkeypatch.setattr(diretorio, "consultar_time", fake_retorna_dados)
    monkeypatch.setattr(diretorio, "listar_cargos", fake_listar_cargos)
    pedido = PedidoExtraido(tipo="admissao", pessoa="Carla Mendes", time="risco", cargo="feiticeiro", nivel="pleno")
    resultado = await validar(pedido)
    assert isinstance(resultado, PrecisaPerguntar)


async def test_desligamento_de_pessoa_inativa_pede_dado_faltante(monkeypatch):
    monkeypatch.setattr(diretorio, "consultar_colaborador", fake_retorna_inativo)
    resultado = await validar(PedidoExtraido(tipo="desligamento", pessoa="Alguem Desligado"))
    assert isinstance(resultado, PrecisaPerguntar)


async def test_desligamento_de_pessoa_inexistente_pede_dado_faltante(monkeypatch):
    monkeypatch.setattr(diretorio, "consultar_colaborador", fake_retorna_none)
    resultado = await validar(PedidoExtraido(tipo="desligamento", pessoa="Ninguem"))
    assert isinstance(resultado, PrecisaPerguntar)
