"""Serviço de sessão do ADK, persistente em SQLite (sobrevive a reinício).

Usa `SqliteSessionService`, não `DatabaseSessionService` — ver a ruling
registrada em `docs/superpowers/specs/2026-12-17-esteira-de-acessos-design.md`
sob "Confirmado no spike": dispensa o extra `sqlalchemy`.
"""

from google.adk.sessions.sqlite_session_service import SqliteSessionService

from esteira import config


def criar_servico_sessao() -> SqliteSessionService:
    config.CAMINHO_DB.parent.mkdir(parents=True, exist_ok=True)
    return SqliteSessionService(db_path=str(config.CAMINHO_DB))
