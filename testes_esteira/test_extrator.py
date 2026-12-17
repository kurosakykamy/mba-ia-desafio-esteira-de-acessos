from esteira.agente.extrator import _construir_instrucao, interpretar_saida


def test_interpreta_pedido_completo():
    pedido = interpretar_saida(
        {"tipo": "admissao", "pessoa": "Carla Mendes", "time": "risco", "cargo": "engenheiro-de-software", "nivel": "pleno"}
    )
    assert pedido.time == "risco"


def test_interpreta_pedido_sem_time_fica_none():
    pedido = interpretar_saida(
        {"tipo": "admissao", "pessoa": "Rodrigo Salles", "time": None, "cargo": "analista-de-produto", "nivel": "pleno"}
    )
    assert pedido.time is None


def test_interpreta_desligamento_sem_campos_extras():
    pedido = interpretar_saida({"tipo": "desligamento", "pessoa": "Marcos Vieira"})
    assert pedido.tipo == "desligamento" and pedido.time is None


def test_instrucao_nao_manda_o_modelo_devolver_o_nome_onde_pede_o_id():
    # Achado da revisão final: a instrução dizia "use o id (a palavra entre
    # parênteses)" enquanto o formato da lista era "id (nome)" — a palavra
    # entre parênteses É o nome, não o id. Isso podia fazer o modelo devolver
    # "engenheiro de software" em vez de "engenheiro-de-software".
    times = [{"id": "risco", "nome": "Risco"}]
    cargos = {"cargos": [{"id": "engenheiro-de-software", "nome": "Engenheiro de software"}], "niveis": ["pleno"]}
    instrucao = _construir_instrucao(times, cargos)

    posicao_risco = instrucao.index("risco")
    posicao_nome_risco = instrucao.index("Risco")
    assert posicao_risco < posicao_nome_risco, "o id deve vir antes do nome na lista, não dentro de parênteses depois dele"
    assert "a palavra entre parênteses" not in instrucao
