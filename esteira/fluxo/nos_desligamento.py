"""Desligamento: revoga todos os acessos da pessoa nos quatro sistemas,
considerando todos os times/canais/papéis que aparecem na política (não só
os do time dela), e insiste até não sobrar nada."""

import asyncio
from dataclasses import dataclass

from esteira.politica import carregar_politica
from esteira.sistemas import chat, github, nuvem
from esteira.sistemas import email as sistema_email

TENTATIVAS_MAX = 5


def _blocos_da_politica(politica: dict) -> list[dict]:
    return [
        politica.get("todos", {}),
        *politica.get("por_time", {}).values(),
        *politica.get("por_nivel", {}).values(),
        politica.get("sensiveis", {}),
    ]


def _unir_times_github(politica: dict) -> list[str]:
    times: set[str] = set()
    for bloco in _blocos_da_politica(politica):
        times.update(bloco.get("times_github", []))
    return sorted(times)


def _unir_canais(politica: dict) -> list[str]:
    canais: set[str] = set()
    for bloco in _blocos_da_politica(politica):
        canais.update(bloco.get("canais", []))
    return sorted(canais)


@dataclass
class EstadoAtual:
    email_existe: bool
    times_github: list[str]
    canais: list[str]
    papeis_nuvem: list[str]


async def levantar_estado(email: str) -> EstadoAtual:
    politica = carregar_politica()
    times_candidatos = _unir_times_github(politica)
    canais_candidatos = _unir_canais(politica)

    async def checar_time(time: str) -> str | None:
        membros = await github.listar_membros(time)
        return time if email in membros else None

    async def checar_canal(canal: str) -> str | None:
        registros = await chat.listar_membros(canal)
        return canal if any(r["email"] == email for r in registros) else None

    contas, times_resultado, canais_resultado, papeis = await asyncio.gather(
        sistema_email.listar_contas(),
        asyncio.gather(*(checar_time(t) for t in times_candidatos)),
        asyncio.gather(*(checar_canal(c) for c in canais_candidatos)),
        nuvem.listar_papeis(email),
    )

    return EstadoAtual(
        email_existe=email in contas,
        times_github=[t for t in times_resultado if t],
        canais=[c for c in canais_resultado if c],
        papeis_nuvem=sorted({p["papel"] for p in papeis}),
    )


def _esta_vazio(estado: EstadoAtual) -> bool:
    return not (estado.email_existe or estado.times_github or estado.canais or estado.papeis_nuvem)


async def _revogar_email(email: str, estado: EstadoAtual) -> list[dict]:
    if not estado.email_existe:
        return []
    efeito = await sistema_email.remover_conta(email)
    return [{"sistema": "email", "recurso": "conta", "efeito": efeito}]


async def _revogar_github(email: str, estado: EstadoAtual) -> list[dict]:
    itens = []
    for time in estado.times_github:
        efeito = await github.remover_membro(time, email)
        itens.append({"sistema": "github", "recurso": time, "efeito": efeito})
    return itens


async def _revogar_chat(email: str, estado: EstadoAtual) -> list[dict]:
    itens = []
    for canal in estado.canais:
        efeito = await chat.remover_membro(canal, email)
        itens.append({"sistema": "chat", "recurso": canal, "efeito": efeito})
    return itens


async def _revogar_nuvem(email: str, estado: EstadoAtual) -> list[dict]:
    itens = []
    for papel in estado.papeis_nuvem:
        efeito = await nuvem.remover_atribuicoes(email, papel)
        itens.append({"sistema": "nuvem", "recurso": papel, "efeito": efeito})
    return itens


async def revogar(email: str, estado: EstadoAtual) -> list[dict]:
    """Revoga tudo que `estado` encontrou, com um ramo paralelo por sistema."""
    resultados = await asyncio.gather(
        _revogar_email(email, estado),
        _revogar_github(email, estado),
        _revogar_chat(email, estado),
        _revogar_nuvem(email, estado),
    )
    return [item for lista in resultados for item in lista]


async def executar_desligamento(email: str, tentativas_max: int = TENTATIVAS_MAX) -> list[dict]:
    """Levanta o estado e revoga, repetindo até não sobrar nada para aquela pessoa."""
    revogados: list[dict] = []
    for _ in range(tentativas_max):
        estado = await levantar_estado(email)
        if _esta_vazio(estado):
            return revogados
        revogados.extend(await revogar(email, estado))

    estado_final = await levantar_estado(email)
    if not _esta_vazio(estado_final):
        raise RuntimeError(f"desligamento de {email} não ficou vazio após {tentativas_max} tentativas")
    return revogados
