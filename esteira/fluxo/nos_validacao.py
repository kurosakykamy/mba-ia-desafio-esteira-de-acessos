"""Valida o pedido extraído contra o diretório real (via MCP), nunca contra
um valor chutado pelo modelo. Dado ausente ou inexistente no diretório gera
uma pergunta ao RH, sem criar nada."""

from dataclasses import dataclass

from esteira import diretorio
from esteira.esquemas import PedidoExtraido


@dataclass
class Valido:
    pedido: PedidoExtraido


@dataclass
class PrecisaPerguntar:
    mensagem: str


ResultadoValidacao = Valido | PrecisaPerguntar


async def validar(pedido: PedidoExtraido) -> ResultadoValidacao:
    if not pedido.pessoa:
        return PrecisaPerguntar("Qual é o nome completo da pessoa?")

    if pedido.tipo == "desligamento":
        return await _validar_desligamento(pedido)
    return await _validar_admissao(pedido)


async def _validar_admissao(pedido: PedidoExtraido) -> ResultadoValidacao:
    if not pedido.time:
        return PrecisaPerguntar(f"Qual é o time de {pedido.pessoa}?")
    time = await diretorio.consultar_time(pedido.time)
    if time is None:
        return PrecisaPerguntar(f'O time "{pedido.time}" não existe. Qual é o time de {pedido.pessoa}?')

    if not pedido.cargo:
        return PrecisaPerguntar(f"Qual é o cargo de {pedido.pessoa}?")
    if not pedido.nivel:
        return PrecisaPerguntar(f"Qual é o nível de {pedido.pessoa}?")

    cargos = await diretorio.listar_cargos()
    cargos_validos = {c["id"] for c in cargos["cargos"]}
    if pedido.cargo not in cargos_validos:
        return PrecisaPerguntar(f'O cargo "{pedido.cargo}" não existe. Qual é o cargo de {pedido.pessoa}?')
    if pedido.nivel not in cargos["niveis"]:
        return PrecisaPerguntar(f'O nível "{pedido.nivel}" não existe. Qual é o nível de {pedido.pessoa}?')

    pedido_resolvido = pedido.model_copy(update={"time": time["id"]})
    return Valido(pedido_resolvido)


async def _validar_desligamento(pedido: PedidoExtraido) -> ResultadoValidacao:
    colaborador = await diretorio.consultar_colaborador(pedido.pessoa)
    if colaborador is None or colaborador.get("situacao") != "ativo":
        return PrecisaPerguntar(
            f"Não encontrei {pedido.pessoa} como colaborador ativo no diretório. Quem deve ser desligado?"
        )
    return Valido(pedido)
