# Esteira de acessos da Nimbus — design

Data: 2026-12-17
Status: aprovado pelo usuário em conversa (decisões abaixo)

## Intenção

Entregar, no fork deste repositório, um agente + workflow + API HTTP (ADK série 2)
que transforma pedidos de RH em texto livre (admissão/desligamento) em exatamente
os acessos definidos por `dados/politica.json`, provisionados nos quatro sistemas
simulados em `nimbus/sistemas.py`, com aprovação humana para o que é sensível,
sem duplicar nem esquecer acesso, e com trilha de auditoria persistente.
O `README.md` final substitui o enunciado e documenta Arquitetura, Garantias e
Como rodar.

## Metas

- Cumprir o contrato de API do enunciado byte a byte (rotas, campos, códigos de status).
- As 5 garantias e a trilha sobrevivem a reinício da API e a falhas injetadas nos sistemas.
- Zero import de `nimbus/`; diretório só via MCP; `dados/`, `nimbus/`, `testes/` intactos.
- Passar o roteiro de 12 passos do "Fluxo do avaliador" do enunciado.

## Não-metas

- Interface visual, autenticação, mudança de cargo/nível de quem já está ativo,
  readmissão, reinício no meio da criação de acessos, notificação real, dois
  pedidos simultâneos, testes automatizados/evals/deploy (tudo listado como
  "Fora de escopo" no enunciado).

## Anti-metas (o que tornaria a entrega reprovada mesmo "funcionando")

- Qualquer efeito `duplicado` no registro dos sistemas, mesmo que limpo depois.
- O modelo decidindo ou inventando acesso, time, cargo ou nível.
- Leitura direta de `dados/diretorio.json` em vez de MCP.
- Acesso sensível criado antes da aprovação do gestor, ou pendência que não
  sobrevive a um restart da API.

## Restrições

- Python ≥3.12, uv, dependências no `pyproject.toml` existente.
- Google ADK série 2, versão **exata 2.2.0** (decisão do usuário: "a do curso").
- Gemini via Google AI Studio; chave em `.env` (fora do Git), `.env.example` versionado
  só com nomes de variável.
- API em `http://localhost:8000`.
- Diretório consultado exclusivamente via MCP (`http://localhost:8765/mcp`).

## Decisões do usuário (as 3 perguntas em aberto)

1. **Versão do ADK:** `2.2.0` exata (não a mais recente).
2. **Modelo/chave:** chave de Google AI Studio fornecida, gravada em `.env`
   (`GOOGLE_API_KEY`), nunca versionada. `MODELO_EXTRACAO=gemini-2.5-flash` por
   padrão, podendo trocar para desenvolver vs. validar por causa da cota diária.
3. **Estágio da aprovação:** sequencial — não sensíveis em paralelo → join →
   pausa de aprovação (se houver sensível) → sensíveis em paralelo → fim.
   Mais determinístico para testes do que rodar a pausa como ramo irmão.

## Approaches considerados (recap, já decidido)

- **API:** FastAPI próprio orquestrando `Runner`/`App` do ADK, em vez do
  `adk api_server` (contrato de rotas incompatível com o exigido). Escolhido:
  FastAPI próprio.
- **Estágio da aprovação:** sequencial (escolhido) vs. ramo irmão paralelo
  (mais fiel à dica do enunciado, mais difícil de testar deterministicamente).
- **Persistência:** SQLite via `DatabaseSessionService` do ADK + tabelas
  próprias para pedidos/trilha (escolhido), em vez de depender só do plugin de
  trilha (o enunciado avisa que a saída do agente não chega ao plugin como
  saída de nó).

## Arquitetura (grafo)

```
START → preparar_contexto (MCP: listar_times + listar_cargos)
      → agente_extrator (LlmAgent + output_schema)
      → validar (código + MCP) ──⟲ RequestInput "dado_faltante" (laço até válido)
      → rota: admissao | desligamento

admissao:  calcular_acessos (código, política)
           → fan-out [email ‖ github ‖ chat ‖ nuvem] (não sensíveis) → join
           → tem sensível? → RequestInput "aprovacao" (nomeia o gestor via MCP)
                             → aprovado? fan-out sensíveis → join : fim
           → consolidar

desligamento: levantar_estado (GETs) → fan-out revogação nos 4 → join
              → verificar_vazio ──⟲ repetir enquanto sobrar → consolidar
```

## Idempotência por sistema

| Sistema | Estratégia |
|---|---|
| email | `POST`; 409 tratado como sucesso (`ja_existia`) |
| github | `PUT` nativo idempotente |
| chat | `Idempotency-Key = sha256(pedido_id\|canal\|email)` estável entre tentativas |
| nuvem | `GET /nuvem/papeis?email=` antes de cada tentativa, pula se `(email,papel)` já existe |

Retry: backoff com teto, só em erro de rede/5xx, tentativas limitadas, cada
tentativa registrada na trilha.

## Desligamento

União de todos os times/canais/papéis que aparecem em `politica.json` (não só
os do time da pessoa) + todos os ids retornados por
`GET /nuvem/papeis?email=`. Laço de pós-condição até o consolidado da pessoa
ficar vazio. Escopado por e-mail.

## Persistência

SQLite em `var/esteira.db` (pasta já ignorada pelo Git):
- `DatabaseSessionService("sqlite+aiosqlite:///var/esteira.db")` para sessões/pausas do ADK.
- Tabelas próprias para pedidos (pedido_id → sessão, pendência aberta/respondida) e trilha.

## Layout de pastas

```
esteira/
  __main__.py  config.py  api.py
  esquemas.py
  politica.py
  diretorio.py
  agente/extrator.py
  fluxo/grafo.py nos_validacao.py nos_admissao.py nos_desligamento.py
  sistemas/cliente.py email.py github.py chat.py nuvem.py
  persistencia/sessoes.py pedidos.py trilha.py
  plugins/trilha_plugin.py
.env.example
testes_esteira/
scripts/avaliador.py
```

Comando de execução: `uv run python -m esteira`.

## O que fica a cargo de quem implementa

- Nome exato das tabelas SQLite e dos campos internos da trilha.
- Texto exato das perguntas ao RH (fora de escopo conforme o enunciado).
- Estrutura interna dos módulos dentro de `fluxo/`, desde que o grafo observável
  (rotas, pausas, paralelismo) corresponda ao desenhado acima.

## Plano de validação

1. Testes unitários determinísticos (política, e-mail, idempotência) sem LLM e sem importar `nimbus`.
2. Testes de integração contra os sistemas simulados (sem LLM) provando ausência de `duplicado` sob falha.
3. Script `scripts/avaliador.py` automatizando os 12 passos do enunciado contra a API real.
4. Ensaio geral em clone limpo do fork.

## Confirmado no spike (Task 1)

Pacote instalado: `google-adk==2.2.0`. Resolve sem conflito junto do pin existente `mcp>=1.20,<2` (o `mcp` subiu para `1.30.x` dentro da faixa `<2`, sem precisar afrouxar o pin que serve `nimbus/diretorio_mcp.py`).

**Import paths confirmados** (a API pública real difere do que a documentação externa do ADK 2.x genérico sugeria — os nomes abaixo são os que existem de fato em `google-adk==2.2.0`):

- `from google.adk.workflow import node, Workflow, JoinNode, START, Edge` — `Workflow(name=..., edges=[("START", node_a, node_b, ...)])`, onde cada elemento do chain pode ser uma tupla (fan-out/fan-in) ou um dict `{valor_da_rota: node}` (roteamento condicional).
- `from google.adk.events.request_input import RequestInput` (também re-exportado em `google.adk.events`). Construtor: `RequestInput(interrupt_id=..., message=..., payload=..., response_schema=...)`. Um nó assíncrono faz `yield RequestInput(...)` para pausar o próprio ramo.
- `from google.adk.apps.app import App` — `App(name=..., root_agent=workflow_ou_llm_agent, resumability_config=...)`.
- `from google.adk.runners import Runner` — `Runner(app=app, session_service=...)`, com `runner.run_async(user_id=..., session_id=..., new_message=types.Content(...))`.
- `from google.adk.sessions.sqlite_session_service import SqliteSessionService` — **substitui** o `DatabaseSessionService("sqlite+aiosqlite:///...")` previsto no design original. `SqliteSessionService(db_path="var/esteira.db")` usa só `aiosqlite` (dependência já adicionada), sem precisar do extra `sqlalchemy`. Confirmado por teste manual: uma segunda instância apontando para o mesmo arquivo recarrega a mesma sessão por id (equivalente a sobreviver a um restart do processo).

**Ruling:** a Task 5 usa `SqliteSessionService`, não `DatabaseSessionService`, revertendo essa escolha do design original. Custo se estiver errado: troca de uma linha de import e do construtor em `esteira/persistencia/sessoes.py`; nenhum outro código depende do tipo concreto do serviço de sessão.

**Fan-out paralelo:** não é `ctx.run_node(..., use_sub_branch=True)` + `asyncio.gather` manual (como a doc pública genérica sugeria). É `@node(parallel_worker=True)` sobre uma função com um único parâmetro `node_input`: o framework automaticamente trata uma lista de entrada como um item por ramo paralelo, rodando cada um via `ctx.run_node(..., use_sub_branch=True)` internamente e esperando com `asyncio.wait(..., FIRST_COMPLETED)`. Confirmado no spike: 4 chamadas com `inicio`/`fim` idênticos (`inicio=192945.046 fim=192945.343` nas quatro), provando concorrência real, não fila.

**Gotcha de binding de parâmetros (vale para todo nó de função daqui para frente):** o padrão de `@node` é `parameter_binding='state'`. Um parâmetro nomeado (ex.: `item`) é procurado em `ctx.state`, **não** no valor de entrada do nó — e falha com `ValueError` se ausente. Para receber o valor bruto que vem do nó anterior, o parâmetro **precisa se chamar exatamente `node_input`**. Isso vale para todas as funções em `esteira/fluxo/*` e `esteira/agente/*`.

**Pausa e retomada confirmadas ponta a ponta:**
- A pausa aparece como um evento com `event.content.parts[].function_call.name == "adk_request_input"` e `.id == interrupt_id`, com os argumentos (`payload`, `message`, `response_schema`) em `function_call.args`.
- Para retomar fora do `adk web`: chamar `runner.run_async` de novo, na mesma sessão, com `new_message=types.Content(role="user", parts=[types.Part(function_response=types.FunctionResponse(id=interrupt_id, name="adk_request_input", response={...}))])`. O `invocation_id` é resolvido automaticamente a partir da função-resposta — não precisa ser rastreado manualmolte pela aplicação.
- Confirmado que a execução **continua pelo grafo** depois do nó retomado: um nó colocado após o nó de pausa (`step_d`) executou de fato após o resume, recebendo o valor da resposta já desembrulhado (`{"result": "ok"}` chega como `"ok"`), e seu resultado apareceu como um novo evento com `output` preenchido. Isso confirma que o nó de aprovação sensível (Task 8) pode ser seguido por um nó de provisionamento que só roda após a aprovação.
- Ramos irmãos a uma pausa seguem adiante: no spike, as 4 execuções paralelas de `step_b` já haviam terminado antes da pausa de `step_c` (pausa sequencial depois do join), então o teste direto de "irmão continua rodando enquanto outro pausa" fica para a Task 8, que tem um nó de aprovação em paralelo com nós não sensíveis já concluídos por desenho.

## Confirmado na Task 6 (agente extrator)

**Modelo:** `gemini-2.5-flash` (sugerido no README) não está mais disponível — a API responde `404` instruindo a trocar para `gemini-3.5-flash-lite`. Usamos `gemini-3-flash-preview` (o próprio default interno do `LlmAgent` na série instalada), confirmado funcionando com ~3s de latência numa chamada real. `MODELO_EXTRACAO` continua configurável via `.env` para trocar o modelo de desenvolvimento pelo de validação, conforme a dica do enunciado sobre cota diária.

**Extração correta e sem chute, testada com o modelo real:** o texto `"Admissão do Rodrigo Salles como analista de produto pleno, começa semana que vem."` (que não cita o time) produziu `{"tipo":"admissao","pessoa":"Rodrigo Salles","time":null,"cargo":"analista-de-produto","nivel":"pleno"}` — o modelo deixou `time` como `null` em vez de adivinhar, confirmando que a instrução "nunca invente um valor" funciona com os nomes de time/cargo/nível injetados dinamicamente via MCP.

**Limitação do framework encontrada (documentar no README final):** quando um `LlmAgent` com `output_schema` roda como nó de um `Workflow` (`mode="single_turn"`), o evento que o próprio nó do agente emite chega ao fluxo de eventos *externo* (o que `runner.run_async` devolve ao chamador) com `event.output == None` — o texto do modelo só aparece em `event.content.parts[].text`. Isso é um comportamento deliberado do runtime (`runners.py:_consume_event_queue` zera `event.output` quando `event.node_info.message_as_output` é `True`, para o stream de eventos voltado à UI do `adk web` não duplicar o texto). **Porém**, internamente o grafo já capturou a saída validada contra o `output_schema` (um `dict`, não texto) *antes* dessa limpeza, e a propaga corretamente como `node_input` para o próximo nó do grafo — confirmado com um nó de teste logo após o extrator, que recebeu o `dict` já estruturado. Conclusão: nós de código após o `agente_extrator` (Task 7 em diante) recebem o pedido já como `dict`/`PedidoExtraido` normalmente; só não se deve depender do `event.output` do nó do agente em si se algum dia se quiser inspecionar esse evento específico pela API/trilha — a trilha (Task 12) registra o pedido extraído explicitamente a partir do nó seguinte, não a partir desse evento do agente, exatamente como o enunciado avisa ("a saída de um agente não chega ao plugin como saída de nó").

## Confirmado/revisto na Task 8 (admissão paralela e pausa de aprovação)

**`@node(parallel_worker=True)` não foi usado para o fan-out dos quatro sistemas.** `provisionar()` usa `asyncio.gather` simples sobre quatro corrotinas (uma por sistema), sem envolver `ctx`/`ctx.run_node` — suficiente para a concorrência real exigida pela Garantia 4 (confirmado por teste: intervalos de `inicio`/`fim` de sistemas diferentes se sobrepõem no registro) e muito mais simples de testar isoladamente, já que `provisionar` é chamada direto nos testes sem precisar de um `Runner`/grafo ao redor.

**Limitação do framework encontrada — pausa de nó único não preserva dado nenhum na retomada (documentar no README final):** a ideia original de um nó só (`executar_admissao`) que calcula a política, provisiona os não sensíveis, `yield RequestInput(...)` e CONTINUA no mesmo corpo de função depois do `yield` para provisionar os sensíveis foi tentada com `@node(rerun_on_resume=True)` e testada à exaustão (nó estático direto sob `START`, nó dinâmico via `ctx.run_node(..., use_sub_branch=True)`, com e sem `ctx.state`). Em todos os casos:
- o código **antes** do `yield RequestInput(...)` nunca reexecutou na retomada (ou seja, não é literalmente "do zero" como a documentação do campo sugere);
- a expressão `resposta = yield RequestInput(...)` sempre avaliou para `None` na retomada, nunca para o valor realmente enviado na resposta;
- `ctx.state[chave] = valor` escrito num nó anterior não foi lido corretamente por um nó posterior (`ctx.state[chave]` lançou `KeyError` mesmo depois do valor ter sido setado), então também não serve para carregar dado através da pausa.

A única forma de pausa confirmada como correta e segura para sobreviver a um restart de processo é a do spike da Task 1: um nó que só faz `yield RequestInput(...)` e nada mais, com `rerun_on_resume=False` (o padrão), cuja saída na retomada é diretamente a resposta desembrulhada — e um nó **separado**, depois dele no grafo, que recebe essa resposta como `node_input` fresco. Esse nó seguinte precisa reobter sozinho qualquer dado de que precise (não pode vir "de carona" pela pausa).

**Decisão adotada:** a admissão com sensíveis foi dividida em duas funções puras e testáveis — `executar_admissao_fase1(...)` (política + provisiona não sensíveis, devolve `email`/`sensiveis`/`tem_sensivel`) e `executar_admissao_fase2(pedido_id, email, sensiveis, aprovado)` (conclui depois da decisão). A amarração real com o `RequestInput`/retomada do ADK — incluindo como a Fase 2 reobtém `email`/`sensiveis` depois da pausa (via a trilha/pedidos persistidos em SQLite, não via `ctx.state`) — é responsabilidade do grafo (Task 10) e da API (Task 11), não deste módulo.

## Confirmado/revisto na Task 10 (grafo raiz)

**Mais uma peça confirmada:** um nó que só pausa (`yield RequestInput(...)`, sem nada depois) e é também o nó **terminal** do grafo não produz nenhum evento externo visível na retomada (o `run_async` da retomada devolve zero eventos) — mesmo a pausa tendo sido respondida corretamente. É preciso um nó **a mais** depois dele, mesmo que só repasse o valor (`async def no_repassar(node_input): yield node_input`), para que a resposta da retomada apareça como um evento de saída que o chamador consiga ler. Confirmado com `node_input` chegando como `dict` corretamente desembrulhado (`{"aprovado": False}`) no nó de repasse.

**Também confirmado:** `input_schema` não é aceito como argumento do decorador `@node(...)` nem do construtor de `FunctionNode`; a forma que funciona é construir o nó normalmente e depois atribuir `no.input_schema = dict` (o campo existe na classe, só não é parâmetro do construtor). Com isso, basta mandar texto JSON como `new_message` que o nó recebe um `dict` já parseado como `node_input`.

**Não existe mais um "grafo raiz" único com roteador interno para admissão/desligamento.** Dado que só a aprovação de sensíveis precisa de pausa real do ADK, `esteira/fluxo/grafo.py` expõe dois grafos pequenos:
- `montar_grafo_extracao(times, cargos) -> Workflow`: `START -> agente_extrator -> validar` (sem pausa; reusado também para a resposta de `dado_faltante`, que vira uma nova chamada de texto combinado, não uma retomada de pausa).
- `montar_grafo_aprovacao() -> Workflow`: `START -> pausa de aprovação -> repassar` (a única pausa real).

Desligamento (`nos_desligamento.executar_desligamento`) e as duas fases da admissão (`nos_admissao.executar_admissao_fase1/fase2`) são chamados como funções Python puras diretamente pela API (Task 11) — não entram no grafo ADK, porque não envolvem o modelo e (fora a aprovação) não pausam.

## Confirmado na Task 11 (API) — a cota diária mordeu de verdade

Exatamente como a dica final do enunciado avisa, a cota gratuita por modelo mordeu durante o próprio desenvolvimento: depois de várias rodadas da suíte chamando o modelo real (Tasks 6, 8, 10 e 11), `gemini-3-flash-preview` bateu no limite diário do nível gratuito (`generativelanguage.googleapis.com/generate_content_free_tier_requests`, limite 20/dia para esse modelo) e passou a responder `429 RESOURCE_EXHAUSTED` — um erro **diferente** do `503` transitório tratado com retentativa em `api._rodar_com_retry_de_modelo` (`429` por cota diária não se resolve com retentativa dentro do mesmo dia).

**Ação tomada:** trocado `MODELO_EXTRACAO` (em `.env` e no default de `esteira/config.py`) de `gemini-3-flash-preview` para `gemini-flash-lite-latest` — um alias para um modelo "lite" diferente, com cota própria (a cota é por modelo exato, não compartilhada) e mais folgada para desenvolvimento iterativo. Reconfirmado com os mesmos três pedidos de teste do Task 6/8 que a extração continua correta (inclusive `time: null` quando o texto não diz o time). Depois da troca, a suíte inteira (59 testes, incluindo os de integração com o modelo real) passou.

**Para a entrega final:** seguindo a própria dica do enunciado ("vale usar um modelo para desenvolver e outro para validar"), o README deve deixar claro que `MODELO_EXTRACAO` é trocável via `.env`, e recomendar medir a cota/latência do modelo escolhido antes da correção — o modelo usado durante todo este desenvolvimento (`gemini-flash-lite-latest`) pode já estar com cota reduzida no dia da avaliação.
