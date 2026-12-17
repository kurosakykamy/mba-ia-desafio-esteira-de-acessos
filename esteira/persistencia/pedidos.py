"""Persistência dos pedidos e pendências — sobrevive a reinício da API."""

import json
import sqlite3
from pathlib import Path
from typing import Any

from esteira.config import CAMINHO_DB

SQL_PEDIDOS = """
CREATE TABLE IF NOT EXISTS pedidos (
    pedido_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    situacao TEXT NOT NULL,
    pedido_json TEXT,
    acessos_json TEXT
);
"""

SQL_PENDENCIAS = """
CREATE TABLE IF NOT EXISTS pendencias (
    pedido_id TEXT NOT NULL,
    pendencia_id TEXT NOT NULL,
    tipo TEXT NOT NULL,
    mensagem TEXT NOT NULL,
    extra_json TEXT,
    respondida INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (pedido_id, pendencia_id)
);
"""

_conexao: sqlite3.Connection | None = None
_caminho_atual: Path | None = None


def inicializar(caminho: Path | str = CAMINHO_DB) -> None:
    global _conexao, _caminho_atual
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    if _conexao is not None:
        _conexao.close()
    _conexao = sqlite3.connect(caminho, check_same_thread=False)
    _conexao.execute(SQL_PEDIDOS)
    _conexao.execute(SQL_PENDENCIAS)
    _conexao.commit()
    _caminho_atual = caminho


def reconectar(caminho: Path | str | None = None) -> None:
    inicializar(caminho if caminho is not None else _caminho_atual)


def _conexao_ativa() -> sqlite3.Connection:
    if _conexao is None:
        inicializar(CAMINHO_DB)
    assert _conexao is not None
    return _conexao


def criar_pedido(pedido_id: str, session_id: str) -> None:
    conexao = _conexao_ativa()
    conexao.execute(
        "INSERT INTO pedidos (pedido_id, session_id, situacao, pedido_json, acessos_json) VALUES (?, ?, ?, NULL, NULL)",
        (pedido_id, session_id, "aguardando_resposta"),
    )
    conexao.commit()


def atualizar_situacao(
    pedido_id: str, situacao: str, pedido: dict | None, acessos: dict | None
) -> None:
    conexao = _conexao_ativa()
    linha = conexao.execute(
        "SELECT pedido_json, acessos_json FROM pedidos WHERE pedido_id = ?", (pedido_id,)
    ).fetchone()
    pedido_json = json.dumps(pedido) if pedido is not None else (linha[0] if linha else None)
    acessos_json = json.dumps(acessos) if acessos is not None else (linha[1] if linha else None)
    conexao.execute(
        "UPDATE pedidos SET situacao = ?, pedido_json = ?, acessos_json = ? WHERE pedido_id = ?",
        (situacao, pedido_json, acessos_json, pedido_id),
    )
    conexao.commit()


def abrir_pendencia(pedido_id: str, pendencia: dict[str, Any]) -> None:
    conexao = _conexao_ativa()
    extra = {k: v for k, v in pendencia.items() if k not in ("id", "tipo", "mensagem")}
    conexao.execute(
        "INSERT INTO pendencias (pedido_id, pendencia_id, tipo, mensagem, extra_json, respondida) "
        "VALUES (?, ?, ?, ?, ?, 0)",
        (pedido_id, pendencia["id"], pendencia["tipo"], pendencia["mensagem"], json.dumps(extra)),
    )
    conexao.commit()


def responder_pendencia(pedido_id: str, pendencia_id: str) -> bool:
    conexao = _conexao_ativa()
    cursor = conexao.execute(
        "UPDATE pendencias SET respondida = 1 WHERE pedido_id = ? AND pendencia_id = ? AND respondida = 0",
        (pedido_id, pendencia_id),
    )
    conexao.commit()
    return cursor.rowcount > 0


def obter_pedido(pedido_id: str) -> dict[str, Any] | None:
    conexao = _conexao_ativa()
    linha = conexao.execute(
        "SELECT situacao, pedido_json, acessos_json FROM pedidos WHERE pedido_id = ?", (pedido_id,)
    ).fetchone()
    if linha is None:
        return None
    situacao, pedido_json, acessos_json = linha

    pendencia_linha = conexao.execute(
        "SELECT pendencia_id, tipo, mensagem, extra_json FROM pendencias "
        "WHERE pedido_id = ? AND respondida = 0 ORDER BY rowid DESC LIMIT 1",
        (pedido_id,),
    ).fetchone()
    pendencia = None
    if pendencia_linha is not None:
        pendencia_id, tipo, mensagem, extra_json = pendencia_linha
        extra = json.loads(extra_json or "{}")
        pendencia = {
            "id": pendencia_id,
            "tipo": tipo,
            "mensagem": mensagem,
            **{k: v for k, v in extra.items() if not k.startswith("_")},
        }

    return {
        "pedido_id": pedido_id,
        "situacao": situacao,
        "pendencia": pendencia,
        "pedido": json.loads(pedido_json) if pedido_json else None,
        "acessos": json.loads(acessos_json) if acessos_json else None,
    }


def obter_pendencia_interna(pedido_id: str, pendencia_id: str) -> dict[str, Any] | None:
    """Devolve a pendência com todos os campos, inclusive os internos
    (prefixo `_`), independente de já ter sido respondida — uso interno da
    API para retomar o ADK depois da decisão, nunca exposto pelo contrato."""
    conexao = _conexao_ativa()
    linha = conexao.execute(
        "SELECT tipo, mensagem, extra_json FROM pendencias WHERE pedido_id = ? AND pendencia_id = ?",
        (pedido_id, pendencia_id),
    ).fetchone()
    if linha is None:
        return None
    tipo, mensagem, extra_json = linha
    return {
        "id": pendencia_id,
        "tipo": tipo,
        "mensagem": mensagem,
        **json.loads(extra_json or "{}"),
    }
