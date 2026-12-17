from esteira.agente.extrator import interpretar_saida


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
