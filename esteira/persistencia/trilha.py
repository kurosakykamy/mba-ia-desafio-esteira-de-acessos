"""Trilha de auditoria por pedido — sobrevive a reinício da API."""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from esteira.config import CAMINHO_DB

SQL_TRILHA = """
CREATE TABLE IF NOT EXISTS trilha (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pedido_id TEXT NOT NULL,
    horario TEXT NOT NULL,
    etapa TEXT NOT NULL,
    detalhe_json TEXT NOT NULL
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
    _conexao.execute(SQL_TRILHA)
    _conexao.commit()
    _caminho_atual = caminho


def reconectar(caminho: Path | str | None = None) -> None:
    inicializar(caminho if caminho is not None else _caminho_atual)


def _conexao_ativa() -> sqlite3.Connection:
    if _conexao is None:
        inicializar(CAMINHO_DB)
    assert _conexao is not None
    return _conexao


def _agora_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def registrar(pedido_id: str, etapa: str, detalhe: dict[str, Any]) -> None:
    conexao = _conexao_ativa()
    conexao.execute(
        "INSERT INTO trilha (pedido_id, horario, etapa, detalhe_json) VALUES (?, ?, ?, ?)",
        (pedido_id, _agora_iso(), etapa, json.dumps(detalhe)),
    )
    conexao.commit()


def listar(pedido_id: str) -> list[dict[str, Any]]:
    conexao = _conexao_ativa()
    linhas = conexao.execute(
        "SELECT horario, etapa, detalhe_json FROM trilha WHERE pedido_id = ? ORDER BY id ASC",
        (pedido_id,),
    ).fetchall()
    return [
        {"horario": horario, "etapa": etapa, "detalhe": json.loads(detalhe_json)}
        for horario, etapa, detalhe_json in linhas
    ]
