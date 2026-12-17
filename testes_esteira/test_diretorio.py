from esteira.diretorio import consultar_colaborador, consultar_time, gestor_do_time


async def test_consultar_time_por_nome_com_acento(nimbus_diretorio):
    time = await consultar_time("Dados")
    assert time["id"] == "dados"


async def test_consultar_time_inexistente(nimbus_diretorio):
    assert await consultar_time("Jurídico") is None


async def test_gestor_do_time_risco(nimbus_diretorio):
    gestor = await gestor_do_time("risco")
    assert gestor == {"nome": "Otávio Lins", "email": "otavio.lins@nimbus.dev"}


async def test_consultar_colaborador_por_email(nimbus_diretorio):
    colaborador = await consultar_colaborador("marcos.vieira@nimbus.dev")
    assert colaborador["time"] == "pagamentos"
