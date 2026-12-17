"""Cálculo de acessos a partir de `dados/politica.json`, reimplementado em
código próprio — nunca importa `nimbus/`."""

import json
import unicodedata
from pathlib import Path
from typing import TypedDict

RAIZ = Path(__file__).resolve().parent.parent
DADOS_POLITICA = RAIZ / "dados" / "politica.json"


class Acessos(TypedDict):
    email: bool
    times_github: list[str]
    canais: list[str]
    papeis_nuvem: list[str]


def carregar_politica(caminho: Path = DADOS_POLITICA) -> dict:
    with caminho.open(encoding="utf-8") as arquivo:
        return json.load(arquivo)


def _sem_repetir(itens: list[str]) -> list[str]:
    return list(dict.fromkeys(itens))


def calcular_acessos(politica: dict, time: str, nivel: str) -> Acessos:
    todos = politica.get("todos", {})
    do_time = politica.get("por_time", {}).get(time, {})
    do_nivel = politica.get("por_nivel", {}).get(nivel, {})
    camadas = (todos, do_time, do_nivel)
    return {
        "email": any(camada.get("email", False) for camada in camadas),
        "times_github": _sem_repetir([t for c in camadas for t in c.get("times_github", [])]),
        "canais": _sem_repetir([t for c in camadas for t in c.get("canais", [])]),
        "papeis_nuvem": _sem_repetir([t for c in camadas for t in c.get("papeis_nuvem", [])]),
    }


def separar_sensiveis(politica: dict, acessos: Acessos) -> tuple[Acessos, Acessos]:
    sensiveis_politica = politica.get("sensiveis", {})
    sensiveis: Acessos = {
        "email": False,
        "times_github": [t for t in acessos["times_github"] if t in sensiveis_politica.get("times_github", [])],
        "canais": [c for c in acessos["canais"] if c in sensiveis_politica.get("canais", [])],
        "papeis_nuvem": [p for p in acessos["papeis_nuvem"] if p in sensiveis_politica.get("papeis_nuvem", [])],
    }
    nao_sensiveis: Acessos = {
        "email": acessos["email"],
        "times_github": [t for t in acessos["times_github"] if t not in sensiveis["times_github"]],
        "canais": [c for c in acessos["canais"] if c not in sensiveis["canais"]],
        "papeis_nuvem": [p for p in acessos["papeis_nuvem"] if p not in sensiveis["papeis_nuvem"]],
    }
    return nao_sensiveis, sensiveis


def _sem_acentos(texto: str) -> str:
    decomposto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in decomposto if not unicodedata.combining(c))


def montar_email(nome_completo: str) -> str:
    partes = nome_completo.split()
    primeiro_nome = _sem_acentos(partes[0]).lower()
    ultimo_sobrenome = _sem_acentos(partes[-1]).lower()
    return f"{primeiro_nome}.{ultimo_sobrenome}@nimbus.dev"
