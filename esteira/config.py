"""Configuração lida do ambiente (.env)."""

import os
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent.parent
load_dotenv(RAIZ / ".env")

GOOGLE_API_KEY = os.environ.get("GOOGLE_API_KEY", "")
MODELO_EXTRACAO = os.environ.get("MODELO_EXTRACAO", "gemini-flash-lite-latest")
URL_MCP_DIRETORIO = os.environ.get("URL_MCP_DIRETORIO", "http://localhost:8765/mcp")
URL_SISTEMAS = os.environ.get("NIMBUS_SISTEMAS_URL", "http://localhost:8100")
CAMINHO_DB = Path(os.environ.get("ESTEIRA_DB_PATH", str(RAIZ / "var" / "esteira.db")))
