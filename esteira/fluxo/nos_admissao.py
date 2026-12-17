"""Admissão: política em código, provisionamento paralelo dos quatro sistemas
e a pausa de aprovação para os acessos sensíveis.

`provisionar` e `no_aprovacao` são funções puras usadas tanto nos testes
quanto no grafo real. A pausa de aprovação do ADK em si (`RequestInput`) e a
retomada do fluxo depois da decisão do gestor são amarradas pelo grafo
(Task 10) e pela API (Task 11): tentativas de encadear tudo num único nó de
grafo usando `rerun_on_resume=True` e `ctx.state` para carregar `email` e
`sensiveis` através da pausa não preservaram esses dados na retomada (ver a
ruling da Task 8 na ledger) — por isso a admissão com sensíveis é exposta
aqui como duas fases puras, com a pausa entre elas orquestrada fora deste
módulo."""

import asyncio
from dataclasses import dataclass

from google.adk.events.request_input import RequestInput

from esteira import diretorio
from esteira.politica import Acessos, calcular_acessos, carregar_politica, montar_email, separar_sensiveis
from esteira.sistemas import chat, github, nuvem
from esteira.sistemas import email as sistema_email


async def _provisionar_email(email: str, acessos: Acessos) -> list[dict]:
    if not acessos["email"]:
        return []
    efeito = await sistema_email.criar_conta(email)
    return [{"sistema": "email", "recurso": "conta", "efeito": efeito}]


async def _provisionar_github(email: str, acessos: Acessos) -> list[dict]:
    itens = []
    for time in acessos["times_github"]:
        efeito = await github.adicionar_membro(time, email)
        itens.append({"sistema": "github", "recurso": time, "efeito": efeito})
    return itens


async def _provisionar_chat(pedido_id: str, email: str, acessos: Acessos) -> list[dict]:
    itens = []
    for canal in acessos["canais"]:
        chave = chat.chave_idempotencia(pedido_id, canal, email)
        efeito = await chat.adicionar_membro(canal, email, chave)
        itens.append({"sistema": "chat", "recurso": canal, "efeito": efeito})
    return itens


async def _provisionar_nuvem(email: str, acessos: Acessos) -> list[dict]:
    itens = []
    for papel in acessos["papeis_nuvem"]:
        efeito = await nuvem.atribuir_papel(email, papel)
        itens.append({"sistema": "nuvem", "recurso": papel, "efeito": efeito})
    return itens


async def provisionar(pedido_id: str, email: str, acessos: Acessos) -> list[dict]:
    """Provisiona os quatro sistemas em paralelo e devolve os itens criados."""
    resultados = await asyncio.gather(
        _provisionar_email(email, acessos),
        _provisionar_github(email, acessos),
        _provisionar_chat(pedido_id, email, acessos),
        _provisionar_nuvem(email, acessos),
    )
    return [item for lista in resultados for item in lista]


async def no_aprovacao(time_id: str, sensiveis: Acessos) -> RequestInput:
    """Monta a pausa de aprovação, nomeando o gestor do time."""
    gestor = await diretorio.gestor_do_time(time_id)
    mensagem = f"{gestor['nome']} aprova os acessos sensíveis a seguir?"
    return RequestInput(message=mensagem, payload={"gestor": gestor, "acessos_sensiveis": sensiveis})


def _tem_algum_acesso(acessos: Acessos) -> bool:
    return bool(acessos["email"] or acessos["times_github"] or acessos["canais"] or acessos["papeis_nuvem"])


@dataclass
class ResultadoFaseUm:
    email: str
    time: str
    sensiveis: Acessos
    criados: list[dict]
    tem_sensivel: bool


async def executar_admissao_fase1(
    pedido_id: str, pessoa: str, time_id: str, cargo: str, nivel: str
) -> ResultadoFaseUm:
    """Calcula a política e provisiona os acessos não sensíveis, em paralelo."""
    politica = carregar_politica()
    acessos = calcular_acessos(politica, time_id, nivel)
    nao_sensiveis, sensiveis = separar_sensiveis(politica, acessos)
    email = montar_email(pessoa)
    criados = await provisionar(pedido_id, email, nao_sensiveis)
    return ResultadoFaseUm(
        email=email,
        time=time_id,
        sensiveis=sensiveis,
        criados=criados,
        tem_sensivel=_tem_algum_acesso(sensiveis),
    )


async def executar_admissao_fase2(
    pedido_id: str, email: str, sensiveis: Acessos, aprovado: bool
) -> list[dict]:
    """Conclui a admissão depois da decisão do gestor; nada é criado se recusado."""
    if not aprovado:
        return []
    return await provisionar(pedido_id, email, sensiveis)
