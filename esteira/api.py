"""API HTTP da esteira de acessos — contrato exato do enunciado.

Cada pedido usa até duas sessões do ADK, com o próprio `pedido_id` como
`session_id`: uma para o grafo de extração/validação (sem pausa) e outra,
só quando existe acesso sensível, para o grafo de aprovação (a única pausa
real do ADK). Ver `esteira/fluxo/grafo.py` e a ruling da Task 8/10 no
documento de design para o porquê de não haver um único grafo com pausas
encadeadas."""

import asyncio
import json
import uuid
from typing import Any

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import JSONResponse
from google.adk.apps.app import App
from google.adk.runners import Runner
from google.genai import types
from google.genai.errors import ServerError

from esteira import diretorio
from esteira.fluxo.grafo import montar_grafo_aprovacao, montar_grafo_extracao
from esteira.fluxo.nos_admissao import executar_admissao_fase1, executar_admissao_fase2
from esteira.fluxo.nos_desligamento import executar_desligamento
from esteira.persistencia import pedidos, trilha
from esteira.persistencia.sessoes import criar_servico_sessao
from esteira.plugins.trilha_plugin import criar_plugin_trilha
from esteira.politica import montar_email

USER_ID = "rh"
APP_EXTRACAO = "esteira_extracao"
APP_APROVACAO = "esteira_aprovacao"
NOME_FUNCAO_REQUEST_INPUT = "adk_request_input"

app = FastAPI(title="Esteira de acessos da Nimbus")

_servico_sessao = None


def _obter_servico_sessao():
    global _servico_sessao
    if _servico_sessao is None:
        _servico_sessao = criar_servico_sessao()
    return _servico_sessao


async def _garantir_sessao(app_name: str, session_id: str) -> None:
    servico = _obter_servico_sessao()
    sessao = await servico.get_session(app_name=app_name, user_id=USER_ID, session_id=session_id)
    if sessao is None:
        await servico.create_session(app_name=app_name, user_id=USER_ID, session_id=session_id)


async def _rodar_ate_pausa_ou_fim(runner: Runner, session_id: str, nova_mensagem: types.Content):
    """Roda o `Runner` e devolve `(interrupt_id, saida)`.

    `interrupt_id` vem preenchido quando o grafo pausou numa `RequestInput`;
    `saida` é o último evento com `output` não nulo (o resultado final,
    quando o grafo concluiu sem pausar ou foi retomado até o fim)."""
    interrupt_id = None
    saida = None
    async for evento in runner.run_async(user_id=USER_ID, session_id=session_id, new_message=nova_mensagem):
        if evento.content and evento.content.parts:
            for parte in evento.content.parts:
                if parte.function_call and parte.function_call.name == NOME_FUNCAO_REQUEST_INPUT:
                    interrupt_id = parte.function_call.id
        if evento.output is not None:
            saida = evento.output
    return interrupt_id, saida


TENTATIVAS_MODELO = 3


async def _rodar_com_retry_de_modelo(runner: Runner, session_id: str, nova_mensagem: types.Content):
    """`_rodar_ate_pausa_ou_fim` com retentativa para `503` transitório do Gemini.

    Confirmado durante o desenvolvimento: `gemini-3-flash-preview` (modelo
    preview) às vezes responde `503 UNAVAILABLE "experiencing high demand"`
    de forma passageira — não é um bug de código, mas precisa de
    retentativa para não derrubar o pedido à toa."""
    espera = 1.0
    for tentativa in range(TENTATIVAS_MODELO):
        try:
            return await _rodar_ate_pausa_ou_fim(runner, session_id, nova_mensagem)
        except ServerError as erro:
            if erro.code != 503 or tentativa == TENTATIVAS_MODELO - 1:
                raise
            await asyncio.sleep(espera)
            espera *= 2


async def _executar_extracao(pedido_id: str, texto: str) -> dict:
    await _garantir_sessao(APP_EXTRACAO, pedido_id)
    times = await diretorio.listar_times()
    cargos = await diretorio.listar_cargos()
    workflow = montar_grafo_extracao(times, cargos)
    app_adk = App(name=APP_EXTRACAO, root_agent=workflow, plugins=[criar_plugin_trilha(pedido_id)])
    runner = Runner(app=app_adk, session_service=_obter_servico_sessao())
    _, saida = await _rodar_com_retry_de_modelo(
        runner, pedido_id, types.Content(role="user", parts=[types.Part(text=texto)])
    )
    return saida


async def _iniciar_aprovacao(pedido_id: str, time_id: str, sensiveis: dict) -> str:
    await _garantir_sessao(APP_APROVACAO, pedido_id)
    workflow = montar_grafo_aprovacao()
    app_adk = App(name=APP_APROVACAO, root_agent=workflow, plugins=[criar_plugin_trilha(pedido_id)])
    runner = Runner(app=app_adk, session_service=_obter_servico_sessao())
    texto = json.dumps({"time": time_id, "sensiveis": sensiveis})
    interrupt_id, _ = await _rodar_ate_pausa_ou_fim(
        runner, pedido_id, types.Content(role="user", parts=[types.Part(text=texto)])
    )
    return interrupt_id


async def _retomar_aprovacao(pedido_id: str, interrupt_id: str, aprovado: bool) -> None:
    await _garantir_sessao(APP_APROVACAO, pedido_id)
    workflow = montar_grafo_aprovacao()
    app_adk = App(name=APP_APROVACAO, root_agent=workflow, plugins=[criar_plugin_trilha(pedido_id)])
    runner = Runner(app=app_adk, session_service=_obter_servico_sessao())
    resposta = types.Content(
        role="user",
        parts=[
            types.Part(
                function_response=types.FunctionResponse(
                    id=interrupt_id, name=NOME_FUNCAO_REQUEST_INPUT, response={"aprovado": aprovado}
                )
            )
        ],
    )
    await _rodar_ate_pausa_ou_fim(runner, pedido_id, resposta)


async def _avancar(pedido_id: str, texto: str) -> None:
    saida = await _executar_extracao(pedido_id, texto)

    if saida["status"] == "precisa_perguntar":
        pedidos.abrir_pendencia(
            pedido_id,
            {
                "id": str(uuid.uuid4()),
                "tipo": "dado_faltante",
                "mensagem": saida["mensagem"],
                "_texto_acumulado": texto,
            },
        )
        trilha.registrar(pedido_id, "dado_faltante", {"mensagem": saida["mensagem"]})
        return

    pedido = saida["pedido"]
    trilha.registrar(pedido_id, "pedido_extraido", pedido)

    if pedido["tipo"] == "desligamento":
        email = montar_email(pedido["pessoa"])
        revogados = await executar_desligamento(email)
        for item in revogados:
            trilha.registrar(pedido_id, "chamada_sistema", item)
        pedidos.atualizar_situacao(pedido_id, "concluido", pedido, {"criados": [], "revogados": revogados})
        return

    resultado = await executar_admissao_fase1(
        pedido_id, pedido["pessoa"], pedido["time"], pedido["cargo"], pedido["nivel"]
    )
    for item in resultado.criados:
        trilha.registrar(pedido_id, "chamada_sistema", item)

    if not resultado.tem_sensivel:
        pedidos.atualizar_situacao(pedido_id, "concluido", pedido, {"criados": resultado.criados, "revogados": []})
        return

    gestor = await diretorio.gestor_do_time(resultado.time)
    interrupt_id = await _iniciar_aprovacao(pedido_id, resultado.time, resultado.sensiveis)
    pedidos.abrir_pendencia(
        pedido_id,
        {
            "id": str(uuid.uuid4()),
            "tipo": "aprovacao",
            "mensagem": f"{gestor['nome']} aprova os acessos sensíveis a seguir?",
            "gestor": gestor,
            "acessos_sensiveis": resultado.sensiveis,
            "_interrupt_id": interrupt_id,
            "_email": resultado.email,
            "_criados_nao_sensiveis": resultado.criados,
        },
    )
    trilha.registrar(pedido_id, "pendencia_aprovacao", {"gestor": gestor, "acessos_sensiveis": resultado.sensiveis})
    pedidos.atualizar_situacao(
        pedido_id, "aguardando_resposta", pedido, {"criados": resultado.criados, "revogados": []}
    )


async def _processar_novo_pedido(pedido_id: str, texto: str) -> None:
    pedidos.criar_pedido(pedido_id, pedido_id)
    try:
        await _avancar(pedido_id, texto)
    except Exception as erro:  # noqa: BLE001 — qualquer falha vira "falhou", nunca 500 silencioso
        trilha.registrar(pedido_id, "falha", {"erro": str(erro)})
        pedidos.atualizar_situacao(pedido_id, "falhou", None, None)


@app.post("/pedidos", status_code=201)
async def criar_pedido_rota(corpo: dict = Body(...)) -> dict:
    pedido_id = str(uuid.uuid4())
    await _processar_novo_pedido(pedido_id, corpo["texto"])
    return pedidos.obter_pedido(pedido_id)


@app.get("/pedidos/{pedido_id}")
async def obter_pedido_rota(pedido_id: str) -> dict:
    pedido = pedidos.obter_pedido(pedido_id)
    if pedido is None:
        raise HTTPException(status_code=404)
    return pedido


@app.get("/pedidos/{pedido_id}/trilha")
async def obter_trilha_rota(pedido_id: str) -> list[dict]:
    if pedidos.obter_pedido(pedido_id) is None:
        raise HTTPException(status_code=404)
    return trilha.listar(pedido_id)


@app.post("/pedidos/{pedido_id}/respostas")
async def responder_rota(pedido_id: str, corpo: dict = Body(...)) -> Any:
    pedido_atual = pedidos.obter_pedido(pedido_id)
    if pedido_atual is None:
        raise HTTPException(status_code=404)

    pendencia_id = corpo["pendencia_id"]
    pendencia_interna = pedidos.obter_pendencia_interna(pedido_id, pendencia_id)
    if pendencia_interna is None:
        return JSONResponse(status_code=409, content={"erro": "não existe pendência com esse id nesse pedido"})
    if not pedidos.responder_pendencia(pedido_id, pendencia_id):
        return JSONResponse(status_code=409, content={"erro": "pendência já respondida"})

    resposta = corpo["resposta"]
    try:
        if pendencia_interna["tipo"] == "dado_faltante":
            texto_resposta = resposta.get("texto", "")
            trilha.registrar(
                pedido_id, "resposta_rh", {"pergunta": pendencia_interna["mensagem"], "resposta": texto_resposta}
            )
            texto_acumulado = pendencia_interna.get("_texto_acumulado", "")
            novo_texto = (
                f"{texto_acumulado}\nPergunta ao RH: {pendencia_interna['mensagem']}\n"
                f"Resposta do RH: {texto_resposta}"
            )
            await _avancar(pedido_id, novo_texto)
        else:  # aprovacao
            aprovado = bool(resposta.get("aprovado"))
            trilha.registrar(pedido_id, "decisao_gestor", {"aprovado": aprovado})
            await _retomar_aprovacao(pedido_id, pendencia_interna["_interrupt_id"], aprovado)
            criados_sensiveis = await executar_admissao_fase2(
                pedido_id, pendencia_interna["_email"], pendencia_interna["acessos_sensiveis"], aprovado
            )
            for item in criados_sensiveis:
                trilha.registrar(pedido_id, "chamada_sistema", item)
            criados_totais = pendencia_interna["_criados_nao_sensiveis"] + criados_sensiveis
            pedido_base = pedidos.obter_pedido(pedido_id)
            pedidos.atualizar_situacao(
                pedido_id, "concluido", pedido_base["pedido"], {"criados": criados_totais, "revogados": []}
            )
    except Exception as erro:  # noqa: BLE001
        trilha.registrar(pedido_id, "falha", {"erro": str(erro)})
        pedidos.atualizar_situacao(pedido_id, "falhou", None, None)

    return pedidos.obter_pedido(pedido_id)
