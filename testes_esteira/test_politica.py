import pytest

from esteira.politica import calcular_acessos, carregar_politica, montar_email, separar_sensiveis


def test_calcula_acessos_pagamentos_junior():
    pol = carregar_politica()
    acessos = calcular_acessos(pol, "pagamentos", "junior")
    assert acessos["email"] is True
    assert acessos["times_github"] == ["pagamentos"]
    assert acessos["canais"] == ["geral", "avisos", "pagamentos"]
    assert acessos["papeis_nuvem"] == ["leitura-basica", "pagamentos-leitura"]


def test_calcula_acessos_plataforma_senior_inclui_sensivel():
    pol = carregar_politica()
    acessos = calcular_acessos(pol, "plataforma", "senior")
    assert set(acessos["times_github"]) == {"plataforma", "infraestrutura"}
    assert set(acessos["papeis_nuvem"]) == {
        "leitura-basica", "infra-leitura", "deploy-homolog", "deploy-producao",
    }


def test_separar_sensiveis_isola_infraestrutura_e_deploy_producao():
    pol = carregar_politica()
    acessos = calcular_acessos(pol, "plataforma", "senior")
    nao_sensiveis, sensiveis = separar_sensiveis(pol, acessos)
    assert sensiveis["times_github"] == ["infraestrutura"]
    assert sensiveis["papeis_nuvem"] == ["deploy-producao"]
    assert "infraestrutura" not in nao_sensiveis["times_github"]
    assert "deploy-producao" not in nao_sensiveis["papeis_nuvem"]


@pytest.mark.parametrize("nome,email", [
    ("Carla Mendes", "carla.mendes@nimbus.dev"),
    ("Rodrigo Salles", "rodrigo.salles@nimbus.dev"),
    ("João da Conceição Vitória", "joao.vitoria@nimbus.dev"),
])
def test_monta_email(nome, email):
    assert montar_email(nome) == email
