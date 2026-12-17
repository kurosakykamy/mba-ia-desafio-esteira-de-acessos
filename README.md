# Esteira de acessos da Nimbus

Agente + workflow + API em Google ADK que transforma um pedido de RH em texto livre (admissão ou desligamento) em exatamente os acessos previstos por `dados/politica.json`, criados uma única vez nos quatro sistemas simulados, com aprovação humana para o que é sensível.

## Arquitetura

A entrega não usa um único grafo com todas as pausas encadeadas. Durante o desenvolvimento (ver `docs/superpowers/specs/2026-12-17-esteira-de-acessos-design.md`), um nó só que calcula a política, provisiona os não sensíveis, pausa numa `RequestInput` e continua depois da retomada (tudo numa função só) foi tentado e descartado: com `rerun_on_resume=True` o código anterior à pausa nunca reexecuta, a expressão `yield RequestInput(...)` nunca devolve o valor real da resposta (sempre `None`), e escrever em `ctx.state` num nó e ler no seguinte lança `KeyError`. A única forma de pausa que sobrevive a um restart de processo é um nó que só faz `yield RequestInput(...)` — sem nada antes nem depois — seguido de um nó separado que recebe a resposta como entrada nova. A arquitetura abaixo é a que resultou disso.

```
POST /pedidos, POST /pedidos/{id}/respostas
        │
        ▼
 esteira/api.py  (orquestra em Python puro; nenhum nó de ADK decide acesso)
        │
        ├──► grafo de extração (sem pausa)         esteira/fluxo/grafo.py:montar_grafo_extracao
        │     START → agente_extrator (LlmAgent) → no_validar
        │
        ├──► política + provisionamento paralelo    esteira/fluxo/nos_admissao.py / nos_desligamento.py
        │     (funções Python puras, não são nós de grafo — não envolvem o modelo)
        │
        └──► grafo de aprovação (a única pausa real) esteira/fluxo/grafo.py:montar_grafo_aprovacao
              START → pausa de aprovação (RequestInput) → repassar
```

**`agente_extrator`** (`esteira/agente/extrator.py:montar_agente`) — único ponto onde o modelo participa. Recebe a lista real de times/cargos/níveis (consultada por MCP) injetada no prompt, para nunca inventar um valor fora dela, e devolve `tipo`/`pessoa`/`time`/`cargo`/`nivel` com `output_schema=PedidoExtraido`. Roda com `mode="single_turn"` porque é um nó de workflow, não um chat.

**`no_validar`** (`esteira/fluxo/grafo.py:22`, lógica em `esteira/fluxo/nos_validacao.py:validar`) — nó de código, sem modelo. Confere o pedido extraído contra o diretório real via MCP (time/cargo/nível existem? colaborador do desligamento está ativo?) e devolve `Valido` ou `PrecisaPerguntar`. Não há pausa de ADK aqui: quando falta ou não existe um dado, `esteira/api.py` cria a própria pendência `dado_faltante` e devolve `aguardando_resposta`; a resposta do RH vira um novo texto combinado, reprocessado do zero por este mesmo grafo (não é retomada de pausa).

**Política e provisionamento** (`esteira/politica.py`, `esteira/fluxo/nos_admissao.py`, `esteira/fluxo/nos_desligamento.py`) — funções Python puras, chamadas direto por `esteira/api.py`, sem passar pelo ADK. Calculam o conjunto de acessos, separam os sensíveis e disparam os quatro sistemas em paralelo com `asyncio.gather` (`nos_admissao.py:57`). O spike da Task 1 confirmou que `@node(parallel_worker=True)` também dá concorrência real dentro do grafo — a escolha de deixar o fan-out fora dele foi deliberada, não por falta de alternativa: `provisionar()` é chamada direto nos testes (`test_nos_admissao.py`) sem precisar de `Runner`/sessão ao redor, e nenhuma das quatro chamadas pausa ou envolve o modelo, então não ganham nada por estarem dentro de um grafo ADK. O requisito observável da Garantia 4 — "os quatro sistemas em paralelo, com intervalos que se sobrepõem no registro" — é sobre o comportamento em runtime, que `asyncio.gather` entrega igual a um nó de grafo, e está verificado abaixo.

**`no_pausa_aprovacao` → `no_repassar_aprovacao`** (`esteira/fluxo/grafo.py:41-55`) — a única pausa real do ADK. O primeiro nó só constrói e `yield`a a `RequestInput` (nomeando o gestor, listando os sensíveis); o segundo só repassa a resposta retomada como saída do grafo. Confirmado que um nó que pausa e é também o nó terminal não produz nenhum evento externo na retomada — por isso o repasse é obrigatório, não cosmético.

**`esteira/api.py`** — a única camada que decide o que fazer com cada resultado: abre/consulta pendências (`esteira/persistencia/pedidos.py`), grava a trilha (`esteira/persistencia/trilha.py`), inicia e retoma as duas sessões de ADK por pedido (uma por grafo, mesmo `pedido_id` como `session_id`) e mapeia tudo para o contrato HTTP.

### Limitações do framework encontradas

- **Pausa de nó único não preserva dado nenhum na retomada**: ver o primeiro parágrafo desta seção. É a limitação mais cara encontrada; a solução foi nunca depender de `ctx.state` nem de `rerun_on_resume=True` através de uma pausa, e sempre reobter o que for preciso da nossa própria persistência (`pedidos.py`/`trilha.py`) depois da retomada.
- **Parâmetro de nó de função**: `@node` só entrega o valor bruto vindo do nó anterior a um parâmetro literalmente chamado `node_input`; qualquer outro nome é procurado em `ctx.state` e lança `ValueError` se ausente.
- **`gemini-2.5-flash` (sugestão original) e `gemini-3-flash-preview`** pararam de responder durante o próprio desenvolvimento — o primeiro com `404` ("no longer available to new users"), o segundo batendo no limite diário do nível gratuito (`429 RESOURCE_EXHAUSTED`, 20 pedidos/dia). `MODELO_EXTRACAO` (`.env`) é trocável por isso; o modelo usado nesta entrega é `gemini-flash-lite-latest`. Veja a seção "Como rodar" antes de validar.
- **`503` transitório do Gemini** ("experiencing high demand") acontece mesmo fora do limite diário; `esteira/api.py:76` (`_rodar_com_retry_de_modelo`) retenta até 3 vezes com backoff antes de desistir.

## Garantias

### Garantia 1 — quem decide acesso é a política

`esteira/politica.py:29` (`calcular_acessos`) soma `todos` + `por_time[time]` + `por_nivel[nivel]` direto de `dados/politica.json`, sem importar nada de `nimbus/`. `esteira/politica.py:42` (`separar_sensiveis`) isola o que está em `politica["sensiveis"]`. O modelo (`esteira/agente/extrator.py`) só devolve `tipo`/`pessoa`/`time`/`cargo`/`nivel`; nenhum desses dois cálculos olha para a saída do modelo além desses quatro campos, e o teste `testes_esteira/test_politica.py` cobre os conjuntos exatos por time e nível.

### Garantia 2 — nada sensível sem o gestor

- A pausa: `esteira/fluxo/grafo.py:41` (`_no_pausa_aprovacao`), construída por `esteira/fluxo/nos_admissao.py:68` (`no_aprovacao`), que busca o gestor do time via MCP (`esteira/diretorio.py:gestor_do_time`) e nomeia-o no `payload`.
- Os não sensíveis entram antes da pausa: `esteira/api.py:137-165` (`_avancar`) chama `executar_admissao_fase1` (que já provisiona os não sensíveis) e só então abre a pendência de aprovação.
- A pendência persiste e sobrevive a um restart: `esteira/persistencia/pedidos.py:85` (`abrir_pendencia`) grava numa tabela SQLite própria; `esteira/persistencia/sessoes.py` usa `SqliteSessionService` para a sessão do ADK. Testado de ponta a ponta derrubando e subindo o processo de verdade em `testes_esteira/test_fim_a_fim.py:test_pendencia_sobrevive_a_reinicio_do_processo`.
- Aprovação/recusa: `esteira/fluxo/nos_admissao.py:106` (`executar_admissao_fase2`) só provisiona os sensíveis se `aprovado=True`; caso contrário devolve lista vazia, sem erro.
- Resposta repetida devolve 409: `esteira/persistencia/pedidos.py:96` (`responder_pendencia`) só marca `respondida=1` na primeira vez (`UPDATE ... WHERE respondida = 0`); `esteira/api.py:227-243` devolve 409 quando isso falha.

### Garantia 3 — cada acesso acontece uma vez só

Cada sistema tem sua própria defesa, nenhuma delas "cria e depois limpa":

- `esteira/sistemas/email.py:9` — `409` da API é tratado como sucesso (`ja_existia`).
- `esteira/sistemas/github.py:9` — `PUT` é idempotente por natureza; só lê `ja_era_membro`.
- `esteira/sistemas/chat.py:12` (`chave_idempotencia`) — chave estável por `(pedido_id, canal, email)`, reenviada em toda tentativa; `esteira/sistemas/chat.py:17` lê `200` (`ja_existia`) vs `201` (`criado`) para nunca contar o registro reaproveitado como novo.
- `esteira/sistemas/nuvem.py:21` (`atribuir_papel`) — a única chamada sem chave de idempotência: faz `GET /nuvem/papeis` **antes** de cada tentativa (linha 23) e, se o `POST` responde `504` (modo `grava_e_falha`, que já gravou antes de falhar), reconfere pelo `GET` (linha 38) em vez de reenviar o `POST` às cegas.
- Retentativa de rede/`503`: `esteira/sistemas/cliente.py:chamar_com_retry` nunca retenta um `504` nem um `2xx/409/404` (são terminais).

Testado sob falha real em `testes_esteira/test_sistemas_cliente.py` (chat e nuvem, isolados) e em `testes_esteira/test_fim_a_fim.py:test_admissao_conclui_sob_falhas_sem_duplicar` (os quatro sistemas juntos, com `chat` indisponível e `nuvem` em `grava_e_falha`), afirmando que nenhuma chamada do registro tem efeito `duplicado`.

### Garantia 4 — os quatro sistemas em paralelo

`esteira/fluxo/nos_admissao.py:57` (`provisionar`) dispara `email`, `github`, `chat` e `nuvem` com `asyncio.gather`, não em sequência. Testado em `testes_esteira/test_nos_admissao.py:test_provisiona_quatro_sistemas_em_paralelo`, que lê `GET /admin/registro` e confere que os intervalos (`inicio`/`fim`) de sistemas diferentes se sobrepõem — não bastaria terminar rápido, precisa estar rodando ao mesmo tempo.

### Garantia 5 — desligamento não deixa sobra

`esteira/fluxo/nos_desligamento.py:24` (`_unir_times_github`) e `:31` (`_unir_canais`) juntam os times/canais que aparecem em **qualquer** bloco da política (não só os do time da pessoa), e `:46` (`levantar_estado`) confere a presença real da pessoa em cada um, mais todos os papéis de nuvem que ela realmente tem (`nuvem.listar_papeis`, sem precisar adivinhar). `:120` (`executar_desligamento`) repete levantar→revogar até o estado vir vazio, tolerando falha a meio caminho. Escopado só pelo e-mail da pessoa — `testes_esteira/test_nos_desligamento.py:test_desligamento_remove_tudo_e_preserva_terceiros` confere que outra pessoa (Priscila) continua intacta.

### Trilha de auditoria

Duas fontes, deliberadamente redundantes (o enunciado avisa que a saída de um agente pode não chegar a um plugin como saída de nó — confirmado na prática: o evento do próprio nó do `LlmAgent` chega com `output=None` no stream externo):

- Checkpoints explícitos em `esteira/api.py` (`trilha.registrar(...)`): o pedido extraído, cada chamada de sistema, a pendência de aprovação, a decisão do gestor, a resposta de dado faltante e qualquer falha.
- `esteira/plugins/trilha_plugin.py:TrilhaPlugin` — hook `on_event_callback` do ADK, registrado em cada `App` construída por `esteira/api.py`, grava um evento por nó do grafo.

Tudo persiste em `esteira/persistencia/trilha.py` (SQLite), lido por `GET /pedidos/{id}/trilha` (`esteira/api.py:220`).

## Como rodar

Pré-requisitos: Python 3.12+, [uv](https://docs.astral.sh/uv/), uma chave do Google AI Studio.

```
cp .env.example .env
# preencha GOOGLE_API_KEY no .env
uv sync
```

Variáveis do `.env`:

| Variável | Obrigatória | Para quê |
|---|---|---|
| `GOOGLE_API_KEY` | sim | chave do Google AI Studio |
| `GOOGLE_GENAI_USE_VERTEXAI` | sim (`FALSE`) | usa a API do AI Studio, não o Vertex AI |
| `MODELO_EXTRACAO` | sim | modelo do agente extrator — meça cota e latência antes de validar; veja "Limitações" acima |

Em três terminais, a partir da raiz do repositório:

```
uv run nimbus-sistemas     # http://localhost:8100
uv run nimbus-diretorio    # http://localhost:8765/mcp
uv run python -m esteira   # http://localhost:8000
```

Para repetir os 12 passos do fluxo do avaliador com os três serviços no ar:

```
uv run python scripts/avaliador.py
```
