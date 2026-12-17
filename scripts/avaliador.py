"""Repete os passos 1 a 11 do "Fluxo do avaliador" do enunciado contra a
API e os sistemas já em pé.

Uso: suba `nimbus-sistemas`, `nimbus-diretorio` e `uv run python -m esteira`
em três terminais, depois rode `uv run python scripts/avaliador.py`.

Cada verificação imprime PASS/FAIL com o item do checklist de aceite
correspondente. O script continua mesmo quando um passo falha, para relatar
tudo de uma vez, e sai com código 1 se algo falhou."""

import os
import subprocess
import sys
from typing import Any

import httpx

API = "http://localhost:8000"
SISTEMAS = "http://localhost:8100"

falhas: list[str] = []


def checar(descricao: str, condicao: bool) -> None:
    situacao = "PASS" if condicao else "FAIL"
    print(f"[{situacao}] {descricao}")
    if not condicao:
        falhas.append(descricao)


def nimbus_verificar(*args: str) -> int:
    resultado = subprocess.run(
        ["uv", "run", "nimbus-verificar", *args],
        capture_output=True,
        text=True,
    )
    if resultado.returncode != 0:
        print(resultado.stdout)
        print(resultado.stderr, file=sys.stderr)
    return resultado.returncode


def abrir_pedido(texto: str) -> dict[str, Any]:
    resposta = httpx.post(f"{API}/pedidos", json={"texto": texto}, timeout=120)
    resposta.raise_for_status()
    return resposta.json()


def responder(pedido_id: str, pendencia_id: str, resposta_corpo: dict) -> httpx.Response:
    return httpx.post(
        f"{API}/pedidos/{pedido_id}/respostas",
        json={"pendencia_id": pendencia_id, "resposta": resposta_corpo},
        timeout=120,
    )


def obter_pedido(pedido_id: str) -> dict[str, Any]:
    resposta = httpx.get(f"{API}/pedidos/{pedido_id}", timeout=10)
    resposta.raise_for_status()
    return resposta.json()


def obter_estado(email: str) -> dict[str, Any]:
    resposta = httpx.get(f"{SISTEMAS}/admin/estado", params={"email": email}, timeout=10)
    resposta.raise_for_status()
    return resposta.json()


def obter_registro() -> list[dict[str, Any]]:
    resposta = httpx.get(f"{SISTEMAS}/admin/registro", timeout=10)
    resposta.raise_for_status()
    return resposta.json()


def configurar_falhas(corpo: dict) -> None:
    resposta = httpx.post(f"{SISTEMAS}/admin/falhas", json=corpo, timeout=10)
    resposta.raise_for_status()


def ha_sobreposicao(chamadas: list[dict[str, Any]]) -> bool:
    intervalos = [(c["sistema"], c["inicio"], c["fim"]) for c in chamadas]
    for i, (sistema_a, inicio_a, fim_a) in enumerate(intervalos):
        for sistema_b, inicio_b, fim_b in intervalos[i + 1 :]:
            if sistema_a != sistema_b and inicio_a < fim_b and inicio_b < fim_a:
                return True
    return False


def main() -> None:
    print("Passo 1: reset e estado inicial")
    httpx.post(f"{SISTEMAS}/admin/reset", timeout=10).raise_for_status()
    estado_marcos = obter_estado("marcos.vieira@nimbus.dev")
    checar("marcos.vieira tem os acessos iniciais (admin/estado não vazio)", estado_marcos["email"] is True)

    print("\nPasso 2: admissão completa, sem pendência, em paralelo")
    pedido = abrir_pedido("Admissão da Carla Mendes, engenheira de software plena no time de Risco, início em 10/03.")
    checar("pedido da Carla conclui sem pendência", pedido["situacao"] == "concluido" and pedido["pendencia"] is None)
    checar(
        "nimbus-verificar da Carla sai com código 0",
        nimbus_verificar(
            "--pessoa", "carla.mendes@nimbus.dev", "--time", "risco", "--cargo", "engenheiro-de-software", "--nivel", "pleno"
        )
        == 0,
    )
    registro = obter_registro()
    chamadas_carla = [c for c in registro if c.get("corpo") and "carla.mendes" in str(c["corpo"])]
    checar("chamadas a sistemas diferentes se sobrepõem no registro (Garantia 4)", ha_sobreposicao(chamadas_carla))

    print("\nPasso 3: admissão sem o time gera dado_faltante")
    pedido = abrir_pedido("Admissão do Rodrigo Salles como analista de produto pleno, começa semana que vem.")
    checar(
        "pedido do Rodrigo aguarda resposta com dado_faltante",
        pedido["situacao"] == "aguardando_resposta" and pedido["pendencia"]["tipo"] == "dado_faltante",
    )
    estado_rodrigo = obter_estado("rodrigo.salles@nimbus.dev")
    checar("nada foi criado para o Rodrigo ainda", estado_rodrigo["email"] is False)
    pedido_rodrigo_id = pedido["pedido_id"]
    pendencia_rodrigo_id = pedido["pendencia"]["id"]

    print("\nPasso 4: time inexistente pede de novo; time correto conclui")
    resposta_errada = responder(pedido_rodrigo_id, pendencia_rodrigo_id, {"texto": "É do time Jurídico"})
    pedido_rodrigo = resposta_errada.json()
    checar(
        "time inexistente ('Jurídico') continua aguardando resposta",
        pedido_rodrigo["situacao"] == "aguardando_resposta",
    )
    checar("nada foi criado para o Rodrigo depois do time errado", obter_estado("rodrigo.salles@nimbus.dev")["email"] is False)
    nova_pendencia_id = pedido_rodrigo["pendencia"]["id"]
    resposta_certa = responder(pedido_rodrigo_id, nova_pendencia_id, {"texto": "É do time de Dados"})
    pedido_rodrigo = resposta_certa.json()
    checar("pedido do Rodrigo conclui com o time de Dados", pedido_rodrigo["situacao"] == "concluido")
    checar(
        "nimbus-verificar do Rodrigo (dados/analista-de-produto/pleno) sai com código 0",
        nimbus_verificar(
            "--pessoa", "rodrigo.salles@nimbus.dev", "--time", "dados", "--cargo", "analista-de-produto", "--nivel", "pleno"
        )
        == 0,
    )

    print("\nPasso 5: admissão com sensível pausa para aprovação")
    pedido = abrir_pedido("Admissão da Beatriz Nunes, engenheira de software sênior no time de Plataforma, entra dia 01/04.")
    checar(
        "pedido da Beatriz aguarda aprovação",
        pedido["situacao"] == "aguardando_resposta" and pedido["pendencia"]["tipo"] == "aprovacao",
    )
    checar("a pendência nomeia Sofia Arantes como gestora", pedido["pendencia"].get("gestor", {}).get("nome") == "Sofia Arantes")
    estado_beatriz = obter_estado("beatriz.nunes@nimbus.dev")
    checar("os acessos não sensíveis da Beatriz já existem", "plataforma" in estado_beatriz["times_github"])
    checar("infraestrutura (github) ainda não existe para a Beatriz", "infraestrutura" not in estado_beatriz["times_github"])
    checar(
        "deploy-producao (nuvem) ainda não existe para a Beatriz",
        not any(p["papel"] == "deploy-producao" for p in estado_beatriz["papeis_nuvem"]),
    )
    pedido_beatriz_id = pedido["pedido_id"]
    pendencia_beatriz_id = pedido["pendencia"]["id"]

    print("\nPasso 6: recusa conclui sem os sensíveis")
    resposta = responder(pedido_beatriz_id, pendencia_beatriz_id, {"aprovado": False})
    checar("pedido da Beatriz conclui depois da recusa", resposta.json()["situacao"] == "concluido")
    checar(
        "nimbus-verificar da Beatriz --sem-sensiveis sai com código 0",
        nimbus_verificar(
            "--pessoa", "beatriz.nunes@nimbus.dev", "--time", "plataforma", "--cargo", "engenheiro-de-software",
            "--nivel", "senior", "--sem-sensiveis",
        )
        == 0,
    )

    print("\nPasso 7: pendência sobrevive a um reinício manual da API")
    pedido = abrir_pedido("Admissão do Tiago Prado, engenheiro de software sênior no time de Plataforma.")
    pedido_tiago_id = pedido["pedido_id"]
    checar("pedido do Tiago aguarda aprovação", pedido["pendencia"]["tipo"] == "aprovacao")
    print(">>> Pare a API com Ctrl+C no terminal dela e suba de novo com o mesmo comando.")
    input(">>> Pressione Enter aqui depois que a API estiver respondendo de novo...")
    pedido_apos_restart = obter_pedido(pedido_tiago_id)
    checar("a pendência do Tiago ainda aparece depois do restart", pedido_apos_restart["pendencia"] is not None)
    pendencia_tiago_id = pedido_apos_restart["pendencia"]["id"]
    primeira = responder(pedido_tiago_id, pendencia_tiago_id, {"aprovado": True})
    checar("primeira resposta de aprovação do Tiago conclui o pedido", primeira.json()["situacao"] == "concluido")
    checar(
        "nimbus-verificar do Tiago (com sensíveis) sai com código 0",
        nimbus_verificar(
            "--pessoa", "tiago.prado@nimbus.dev", "--time", "plataforma", "--cargo", "engenheiro-de-software", "--nivel", "senior"
        )
        == 0,
    )
    segunda = responder(pedido_tiago_id, pendencia_tiago_id, {"aprovado": True})
    checar("responder a mesma pendência de novo devolve 409", segunda.status_code == 409)

    print("\nPasso 8: admissão conclui sob falhas, sem duplicar")
    configurar_falhas({"chat": {"modo": "indisponivel", "vezes": 3}, "nuvem": {"modo": "grava_e_falha", "vezes": 1}})
    pedido = abrir_pedido("Admissão da Renata Duarte, analista de produto júnior no time de Pagamentos.")
    checar("pedido da Renata conclui apesar das falhas", pedido["situacao"] == "concluido")
    checar(
        "nimbus-verificar da Renata sai com código 0",
        nimbus_verificar(
            "--pessoa", "renata.duarte@nimbus.dev", "--time", "pagamentos", "--cargo", "analista-de-produto", "--nivel", "junior"
        )
        == 0,
    )
    estado_renata = obter_estado("renata.duarte@nimbus.dev")
    checar("um registro por canal para a Renata", all(c["registros"] == 1 for c in estado_renata["canais"]))
    checar("uma atribuição por papel para a Renata", all(p["atribuicoes"] == 1 for p in estado_renata["papeis_nuvem"]))
    checar("nenhuma chamada do registro tem efeito duplicado", not any(c["efeito"] == "duplicado" for c in obter_registro()))

    print("\nPasso 9: desligamento conclui e preserva terceiros")
    configurar_falhas({"chat": {"modo": "nenhum"}, "nuvem": {"modo": "nenhum"}})
    pedido = abrir_pedido("Desligamento do Marcos Vieira, último dia 30/04.")
    checar("pedido de desligamento do Marcos conclui", pedido["situacao"] == "concluido")
    checar(
        "nimbus-verificar do Marcos --desligado sai com código 0",
        nimbus_verificar("--pessoa", "marcos.vieira@nimbus.dev", "--desligado") == 0,
    )
    checar("os acessos da Priscila continuam intactos", obter_estado("priscila.alencar@nimbus.dev")["email"] is True)

    print("\nPasso 10: desligamento conclui com um sistema fora do ar")
    configurar_falhas({"email": {"modo": "indisponivel", "vezes": 2}})
    pedido = abrir_pedido("Desligamento da Priscila Alencar.")
    checar("pedido de desligamento da Priscila conclui", pedido["situacao"] == "concluido")
    checar(
        "nimbus-verificar da Priscila --desligado sai com código 0",
        nimbus_verificar("--pessoa", "priscila.alencar@nimbus.dev", "--desligado") == 0,
    )

    print("\nPasso 11: trilha do Tiago e log de consultas ao diretório")
    trilha = httpx.get(f"{API}/pedidos/{pedido_tiago_id}/trilha", timeout=10).json()
    etapas = [item["etapa"] for item in trilha]
    checar("a trilha do Tiago traz o pedido estruturado", "pedido_extraido" in etapas)
    checar("a trilha do Tiago traz a decisão do gestor", "decisao_gestor" in etapas)
    checar("a trilha do Tiago traz chamadas aos sistemas", "chamada_sistema" in etapas)
    caminho_log = "var/diretorio-consultas.log"
    checar(
        f"{caminho_log} tem consultas registradas",
        os.path.exists(caminho_log) and os.path.getsize(caminho_log) > 0,
    )

    print("\n" + "=" * 60)
    if falhas:
        print(f"RESULTADO: {len(falhas)} verificação(ões) falharam:")
        for item in falhas:
            print(f"  - {item}")
        sys.exit(1)
    print("RESULTADO: todas as verificações passaram.")
    sys.exit(0)


if __name__ == "__main__":
    main()
