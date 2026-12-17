"""Modelos Pydantic do contrato da API e do pedido extraído pelo agente."""

from typing import Literal

from pydantic import BaseModel


class PedidoExtraido(BaseModel):
    tipo: Literal["admissao", "desligamento"]
    pessoa: str
    time: str | None = None
    cargo: str | None = None
    nivel: str | None = None


class ItemAcesso(BaseModel):
    sistema: str
    recurso: str


class Pendencia(BaseModel):
    id: str
    tipo: Literal["dado_faltante", "aprovacao"]
    mensagem: str
    gestor: dict | None = None
    acessos_sensiveis: dict | None = None


class RespostaPendencia(BaseModel):
    pendencia_id: str
    resposta: dict


class PedidoResposta(BaseModel):
    pedido_id: str
    situacao: Literal["aguardando_resposta", "concluido", "falhou"]
    pendencia: Pendencia | None = None
    pedido: dict | None = None
    acessos: dict | None = None
