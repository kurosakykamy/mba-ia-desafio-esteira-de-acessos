"""Monta os grafos ADK usados pela API.

Depois da Task 8/Task 9's achados (ver a ruling da Task 8 e a seção
"Confirmado/revisto na Task 8" do documento de design), o desenho deixou de
ser um único grafo gigante com rotas e pausas encadeadas: apenas a aprovação
de acessos sensíveis precisa de uma pausa real do ADK (`RequestInput`). A
extração/validação roda num grafo sem pausa (inclusive para as respostas de
`dado_faltante`, que a API reenvia como uma nova chamada de texto, não como
retomada de uma pausa). O desligamento e as duas fases da admissão
(`executar_admissao_fase1`/`fase2`) são funções puras chamadas direto pela
API — não precisam de nó de grafo, pois não envolvem o modelo nem pausam."""

from google.adk.events.request_input import RequestInput
from google.adk.workflow import Workflow, node

from esteira.agente.extrator import montar_agente
from esteira.esquemas import PedidoExtraido
from esteira.fluxo.nos_admissao import no_aprovacao
from esteira.fluxo.nos_validacao import Valido, validar


async def _no_validar(node_input):
    pedido = PedidoExtraido.model_validate(node_input)
    resultado = await validar(pedido)
    if isinstance(resultado, Valido):
        return {"status": "valido", "pedido": resultado.pedido.model_dump()}
    return {"status": "precisa_perguntar", "mensagem": resultado.mensagem}


def montar_grafo_extracao(times: list[dict], cargos: dict) -> Workflow:
    """`START -> agente_extrator -> validar`, sem pausa.

    Usado tanto para o texto original do pedido quanto, de novo, para o
    texto combinado quando o RH responde uma pendência de `dado_faltante`.
    """
    agente = montar_agente(times, cargos)
    no_validar = node(_no_validar, name="no_validar")
    return Workflow(name="grafo_extracao", edges=[("START", agente, no_validar)])


async def _no_pausa_aprovacao(node_input: dict):
    pedido_input = await no_aprovacao(node_input["time"], node_input["sensiveis"])
    yield pedido_input


async def _no_repassar_aprovacao(node_input):
    yield node_input


def montar_grafo_aprovacao() -> Workflow:
    """`START -> pausa de aprovação -> repassar`, a única pausa real do ADK.

    O primeiro `run_async` espera `node_input` = `{"time": ..., "sensiveis": ...}`
    (serializado como JSON no `new_message`). Depois de retomado com
    `{"aprovado": bool}`, o nó seguinte apenas repassa essa resposta como
    saída final do grafo, que é o que a API lê para decidir a Fase 2."""
    no_pausa = node(_no_pausa_aprovacao, name="no_pausa_aprovacao")
    no_pausa.input_schema = dict
    no_repassar = node(_no_repassar_aprovacao, name="no_repassar_aprovacao")
    return Workflow(name="grafo_aprovacao", edges=[("START", no_pausa, no_repassar)])
