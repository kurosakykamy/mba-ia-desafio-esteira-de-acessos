"""Plugin ADK que grava cada evento de nó do grafo na trilha de auditoria.

Complementa, não substitui, os registros explícitos que `esteira/api.py` já
faz para o pedido extraído e a decisão do gestor — o enunciado avisa que a
saída de um agente pode não chegar ao plugin como saída de nó (confirmado na
Task 6: o evento do próprio nó do `LlmAgent` chega com `output=None`), então
os pontos mais importantes da trilha não dependem só deste plugin."""

from typing import Any

from google.adk.agents.invocation_context import InvocationContext
from google.adk.events.event import Event
from google.adk.plugins.base_plugin import BasePlugin

from esteira.persistencia import trilha


class TrilhaPlugin(BasePlugin):
    def __init__(self, pedido_id: str):
        super().__init__(name=f"trilha_{pedido_id}")
        self._pedido_id = pedido_id

    async def on_event_callback(self, *, invocation_context: InvocationContext, event: Event) -> None:
        if event.partial:
            return None
        detalhe: dict[str, Any] = {"autor": event.author}
        if event.output is not None:
            detalhe["saida"] = event.output
        trilha.registrar(self._pedido_id, f"no:{event.author}", detalhe)
        return None


def criar_plugin_trilha(pedido_id: str) -> BasePlugin:
    return TrilhaPlugin(pedido_id)
