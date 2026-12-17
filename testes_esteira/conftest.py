import socket
import subprocess
import sys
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
