import os
import socket
import subprocess
import time
from pathlib import Path

import httpx
import pytest

RAIZ = Path(__file__).resolve().parent.parent


def _esperar_porta(host: str, porta: int, tempo_limite: float = 10.0) -> None:
    fim = time.monotonic() + tempo_limite
    while time.monotonic() < fim:
        try:
            with socket.create_connection((host, porta), timeout=0.5):
                return
        except OSError:
            time.sleep(0.1)
    raise TimeoutError(f"{host}:{porta} não respondeu em {tempo_limite}s")


def _subir_servico(comando: str, porta: int) -> subprocess.Popen:
    processo = subprocess.Popen(
        ["uv", "run", comando],
        cwd=RAIZ,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _esperar_porta("127.0.0.1", porta)
    except TimeoutError:
        processo.terminate()
        processo.wait(timeout=5)
        raise
    return processo


@pytest.fixture(scope="session")
def nimbus_diretorio():
    processo = _subir_servico("nimbus-diretorio", 8765)
    yield
    processo.terminate()
    processo.wait(timeout=5)


@pytest.fixture(scope="session")
def nimbus_sistemas_servico():
    processo = _subir_servico("nimbus-sistemas", 8100)
    yield
    processo.terminate()
    processo.wait(timeout=5)


@pytest.fixture
def nimbus_sistemas(nimbus_sistemas_servico):
    httpx.post("http://localhost:8100/admin/reset", timeout=10).raise_for_status()
    yield


@pytest.fixture
def cliente_api(nimbus_sistemas, nimbus_diretorio, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from esteira import config
    from esteira.persistencia import pedidos, trilha

    monkeypatch.setattr(config, "CAMINHO_DB", tmp_path / "sessao.db")
    pedidos.inicializar(tmp_path / "pedidos.db")
    trilha.inicializar(tmp_path / "trilha.db")

    import esteira.api as api_module

    api_module._servico_sessao = None

    return TestClient(api_module.app)


class ServidorApiSubprocesso:
    def __init__(self, env: dict):
        self._env = env
        self._processo: subprocess.Popen | None = None
        self.subir()

    def subir(self) -> None:
        self._processo = subprocess.Popen(
            ["uv", "run", "python", "-m", "esteira"],
            cwd=RAIZ,
            env=self._env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        _esperar_porta("127.0.0.1", 8000, tempo_limite=20.0)

    def reiniciar(self) -> None:
        self._processo.terminate()
        self._processo.wait(timeout=10)
        self.subir()

    def encerrar(self) -> None:
        if self._processo and self._processo.poll() is None:
            self._processo.terminate()
            self._processo.wait(timeout=10)


@pytest.fixture
def servidor_api_subprocesso(tmp_path, nimbus_sistemas, nimbus_diretorio):
    env = os.environ.copy()
    env["ESTEIRA_DB_PATH"] = str(tmp_path / "esteira.db")
    servidor = ServidorApiSubprocesso(env)
    yield servidor
    servidor.encerrar()
