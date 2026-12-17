"""Agente que extrai o pedido estruturado do texto livre do RH.

O modelo só classifica e extrai campos; nunca decide acesso. Times, cargos e
níveis vêm do diretório (via MCP) e são injetados no prompt para que o
modelo nunca invente um valor que não existe."""

from google.adk.agents.llm_agent import LlmAgent

from esteira import config
from esteira.esquemas import PedidoExtraido


def _construir_instrucao(times: list[dict], cargos: dict) -> str:
    nomes_times = ", ".join(f"{t['id']} ({t['nome']})" for t in times)
    nomes_cargos = ", ".join(f"{c['id']} ({c['nome']})" for c in cargos["cargos"])
    niveis = ", ".join(cargos["niveis"])
    return (
        "Você extrai pedidos de RH em português para a esteira de acessos da Nimbus.\n"
        "Classifique o pedido como admissao ou desligamento e identifique o nome completo da pessoa.\n"
        "Numa admissao, identifique também o time, o cargo e o nível.\n"
        f"Os times válidos são (id seguido do nome entre parênteses): {nomes_times}.\n"
        f"Os cargos válidos são (id seguido do nome entre parênteses): {nomes_cargos}.\n"
        f"Os níveis válidos são: {niveis}.\n"
        "Para time e cargo, devolva sempre o id (a palavra que vem antes do parêntese acima), em"
        " minúsculas, nunca o nome entre parênteses.\n"
        "Se o pedido não disser um desses campos, ou citar um time, cargo ou nível que não está"
        " nas listas acima, deixe o campo correspondente como null. Nunca invente, corrija ou"
        " adivinhe um valor que o texto não disse claramente."
    )


def montar_agente(times: list[dict], cargos: dict) -> LlmAgent:
    return LlmAgent(
        name="agente_extrator",
        model=config.MODELO_EXTRACAO,
        instruction=_construir_instrucao(times, cargos),
        output_schema=PedidoExtraido,
        mode="single_turn",
    )


def interpretar_saida(bruto: dict) -> PedidoExtraido:
    return PedidoExtraido.model_validate(bruto)
