# Esteira de Acessos da Nimbus Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the ADK agent + workflow + FastAPI service (`esteira/`) that turns free-text HR requests into policy-exact accesses across the four simulated Nimbus systems, with manager approval for sensitive accesses, exactly-once provisioning under injected faults, parallel four-system fan-out, clean offboarding, and a restart-durable audit trail — matching the API contract in `README.md` (current enunciado) byte for byte.

**Architecture:** A FastAPI app on port 8000 wraps a Google ADK `Runner`/`App` running one `Workflow` graph per request type. Code nodes do directory lookups (via MCP), policy math, and system calls; one `LlmAgent` node extracts the structured request. Two `RequestInput`-style pauses exist: `dado_faltante` (validation loop) and `aprovacao` (manager sign-off, sensitive accesses only). SQLite (`var/esteira.db`) backs ADK's `DatabaseSessionService` plus hand-rolled tables for pedidos and the audit trail, so pauses and the trail survive an API restart.

**Tech Stack:** Python ≥3.12, uv, FastAPI, uvicorn, google-adk==2.2.0, mcp (existing pin, `mcp>=1.20,<2`), httpx, aiosqlite, python-dotenv, pytest, pytest-asyncio.

**Spec:** `docs/superpowers/specs/2026-12-17-esteira-de-acessos-design.md` (and the enunciado at `README.md`, to be replaced at the end — read both; the design doc is the agreed interpretation, the enunciado is the literal contract the evaluator checks).

## Global Constraints

- Python ≥3.12, project managed by uv; add dependencies to the existing `pyproject.toml` via `uv add`.
- `google-adk` pinned to the **exact** version `2.2.0`, series 2 (user decision — "a do curso").
- Gemini via `GOOGLE_API_KEY` (Google AI Studio) read from `.env`; `.env.example` versions only variable names, no secrets.
- The API responds on `http://localhost:8000`, started by one documented command (`uv run python -m esteira`).
- `dados/`, `nimbus/`, `testes/` must stay byte-identical to the base repo — never edit them.
- Solution code must not import anything from `nimbus/`; the access set is recomputed from `dados/politica.json` independently.
- The directory is queried **only** through MCP (`http://localhost:8765/mcp`), tools `listar_times`, `consultar_time`, `listar_cargos`, `consultar_colaborador` — never read `dados/diretorio.json` directly.
- Access set = `todos` + `por_time[time]` + `por_nivel[nivel]`, deduplicated; `sensiveis` marks what needs manager approval.
- Email = first name + last surname, lowercase, no accents, dot-separated, `@nimbus.dev`.
- No system call may ever show effect `duplicado` in `/admin/registro`, even transiently.
- The four systems are provisioned in parallel per admission; their registry call intervals must overlap.
- Offboarding removes every team/channel/cloud-role assignment the policy or the live cloud state shows for that person, and touches nobody else.
- A pending approval names the manager, survives an API restart, and a repeated answer returns 409.
- The audit trail per request persists across restarts and is readable via `GET /pedidos/{id}/trilha`.

## Review Focus

- Time/cargo/nível named in the text but absent from the directory (e.g. "Jurídico") must produce a **new** `dado_faltante` question, not a guess and not a 500 — covered in Task 7's validation tests.
- An unknown or already-resolved `pedido_id`/`pendencia_id` on `GET /pedidos/{id}`, `GET /pedidos/{id}/trilha`, or `POST /pedidos/{id}/respostas` must return exactly 404 or 409 per the contract, never a 500 — covered in Task 11's route tests.
- `nuvem`'s `grava_e_falha` mode applies the write and then returns 504; a retry that skips the pre-check `GET /nuvem/papeis?email=` creates a duplicate — covered in Task 4's system-client tests.
- An API restart while an `aprovacao` pendency is open must leave the pendency and the trail intact, and the post-restart answer must still complete the request — covered in Task 5 (persistence round-trip) and Task 13 (end-to-end restart scenario).
- Answering an already-answered pendency (either type) must return 409 and change nothing, including after a restart — covered in Task 11's route tests and Task 13's end-to-end scenario.

---

## File Structure

```
esteira/
  __init__.py
  __main__.py              # uv run python -m esteira — starts uvicorn on :8000
  config.py                # env vars: GOOGLE_API_KEY, MODELO_EXTRACAO, URLs, DB path
  esquemas.py               # Pydantic models: contract I/O + internal PedidoExtraido
  politica.py               # calcular_acessos, separar_sensiveis, montar_email — no nimbus import
  diretorio.py              # async MCP client wrapping the 4 directory tools
  agente/
    extrator.py              # LlmAgent definition + prompt assembly
  sistemas/
    cliente.py                # shared httpx client + retry/backoff helper
    email.py github.py chat.py nuvem.py   # one idempotent create/remove pair each
  fluxo/
    grafo.py                  # assembles the root Workflow from the nodes below
    nos_validacao.py          # extraction post-processing + dado_faltante loop
    nos_admissao.py           # policy, parallel fan-out/join, aprovacao pause
    nos_desligamento.py       # state gather, parallel revoke, drain-until-empty loop
  persistencia/
    sessoes.py                 # DatabaseSessionService wiring (sqlite+aiosqlite)
    pedidos.py                  # pedido/pendencia table: create/read/answer/mark-done
    trilha.py                    # trilha table: append event / list by pedido_id
  plugins/
    trilha_plugin.py              # ADK plugin hooking node start/end into trilha.py
  api.py                       # FastAPI app, the 4 contract routes
scripts/
  spike_adk.py                 # throwaway — Task 1 capability probe (deleted after)
  avaliador.py                  # automates the enunciado's 12-step evaluator flow
testes_esteira/
  conftest.py
  test_politica.py
  test_diretorio.py
  test_sistemas_cliente.py
  test_persistencia.py
  test_nos_validacao.py
  test_api.py
  test_fim_a_fim.py             # Task 13's failure-injection scenario
.env.example
README.md                    # rewritten last, Task 15
.gitignore                   # add .idea/
```

---

### Task 1: Dependency setup and ADK capability spike

**Files:**
- Modify: `pyproject.toml`, `uv.lock` (via `uv add`)
- Create (throwaway, deleted at end of task): `scripts/spike_adk.py`

**Interfaces:**
- Produces: confirmed import paths and call signatures for `google.adk.workflow.Workflow`, `RequestInput`, `ctx.run_node(..., use_sub_branch=True)`, `DatabaseSessionService`, and the client-side resume call — written down in this task's final step so Tasks 6–11 can rely on them without re-deriving.

- [ ] **Step 1: Add dependencies**

Run: `uv add "google-adk==2.2.0" aiosqlite python-dotenv pytest-asyncio` (dev group for `pytest-asyncio`: `uv add --group dev pytest-asyncio`)
Expected: `uv sync` completes with no version conflict against the existing `mcp>=1.20,<2` pin. If `google-adk==2.2.0` forces a `mcp` range incompatible with `<2`, stop and report the conflict before continuing (do not loosen the `nimbus`-serving pin without flagging it).

- [ ] **Step 2: Write `scripts/spike_adk.py`**

A minimal `Workflow` with three nodes: `step_a` (returns a list of 4 items), `step_b` (fans the list out via `ctx.run_node(worker, item, use_sub_branch=True)` for each item without awaiting, then `asyncio.gather`s them, where `worker` sleeps 0.3s and returns `f"done {item}"`), `step_c` (yields `RequestInput(message="confirme?")`). Drive it with a `Runner` + in-memory session, print the interrupt payload, then build and send the matching function-response to resume, and print the final result.

- [ ] **Step 3: Run the spike**

Run: `uv run python scripts/spike_adk.py`
Expected: the four worker calls' printed start/end timestamps overlap (proving real concurrency, not a queue), and the run resumes to completion after the function-response is sent, without using `adk web`.

- [ ] **Step 4: Record findings and delete the spike**

Write the confirmed signatures (exact import paths, `RequestInput` constructor args, the function-response shape used to resume, the `run_node`/`use_sub_branch` call) as a short note appended to `docs/superpowers/specs/2026-12-17-esteira-de-acessos-design.md` under a new `## Confirmado no spike` heading. Delete `scripts/spike_adk.py`.

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml uv.lock docs/superpowers/specs/2026-12-17-esteira-de-acessos-design.md
git commit -m "chore: pin google-adk 2.2.0 and confirm workflow capabilities"
```

---

### Task 2: Política em código e esquemas

**Files:**
- Create: `esteira/politica.py`, `esteira/esquemas.py`
- Test: `testes_esteira/test_politica.py`

**Interfaces:**
- Produces:
  - `politica.carregar_politica(caminho: Path = DADOS_POLITICA) -> dict`
  - `politica.calcular_acessos(politica: dict, time: str, nivel: str) -> Acessos` where `Acessos` is a `TypedDict`/`dataclass` with `email: bool`, `times_github: list[str]`, `canais: list[str]`, `papeis_nuvem: list[str]` (deduplicated, order-preserving)
  - `politica.separar_sensiveis(politica: dict, acessos: Acessos) -> tuple[Acessos, Acessos]` → `(nao_sensiveis, sensiveis)`
  - `politica.montar_email(nome_completo: str) -> str` → first name + last surname rule
  - `esquemas.PedidoExtraido`, `esquemas.Pendencia`, `esquemas.RespostaPendencia`, `esquemas.PedidoResposta` (the 5-field contract object), `esquemas.ItemAcesso` Pydantic models matching the contract's JSON shapes exactly (field names in Portuguese as in the enunciado: `pedido_id`, `situacao`, `pendencia`, `pedido`, `acessos`).

- [ ] **Step 1: Write failing tests for `calcular_acessos`**

```python
def test_calcula_acessos_pagamentos_junior():
    pol = carregar_politica()
    acessos = calcular_acessos(pol, "pagamentos", "junior")
    assert acessos["email"] is True
    assert acessos["times_github"] == ["pagamentos"]
    assert acessos["canais"] == ["geral", "avisos", "pagamentos"]
    assert acessos["papeis_nuvem"] == ["leitura-basica", "pagamentos-leitura"]

def test_calcula_acessos_plataforma_senior_inclui_sensivel():
    pol = carregar_politica()
    acessos = calcular_acessos(pol, "plataforma", "senior")
    assert set(acessos["times_github"]) == {"plataforma", "infraestrutura"}
    assert set(acessos["papeis_nuvem"]) == {
        "leitura-basica", "infra-leitura", "deploy-homolog", "deploy-producao",
    }

def test_separar_sensiveis_isola_infraestrutura_e_deploy_producao():
    pol = carregar_politica()
    acessos = calcular_acessos(pol, "plataforma", "senior")
    nao_sensiveis, sensiveis = separar_sensiveis(pol, acessos)
    assert sensiveis["times_github"] == ["infraestrutura"]
    assert sensiveis["papeis_nuvem"] == ["deploy-producao"]
    assert "infraestrutura" not in nao_sensiveis["times_github"]
    assert "deploy-producao" not in nao_sensiveis["papeis_nuvem"]
```

Values taken verbatim from `dados/politica.json`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest testes_esteira/test_politica.py -v`
Expected: FAIL — `politica` module not defined.

- [ ] **Step 3: Implement `esteira/politica.py`**

Read `dados/politica.json` directly (this is solution config data, not `nimbus/`). Compute the three-layer union with `dict.fromkeys` for order-preserving dedup, exactly mirroring the shape `nimbus/estado.py:calcular_acessos` uses for reference only — do not import it.

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest testes_esteira/test_politica.py -v`
Expected: PASS

- [ ] **Step 5: Write failing test for `montar_email`**

```python
@pytest.mark.parametrize("nome,email", [
    ("Carla Mendes", "carla.mendes@nimbus.dev"),
    ("Rodrigo Salles", "rodrigo.salles@nimbus.dev"),
    ("João da Conceição Vitória", "joao.vitoria@nimbus.dev"),
])
def test_monta_email(nome, email):
    assert montar_email(nome) == email
```

- [ ] **Step 6: Run, then implement `montar_email`, then run again**

Run: `uv run pytest testes_esteira/test_politica.py -v` (expect FAIL, then implement using `unicodedata.normalize("NFKD", ...)` stripping combining marks, first token + last token of the name, then PASS).

- [ ] **Step 7: Define `esteira/esquemas.py`**

Plain Pydantic models for the 5-field pedido object (`pedido_id: str`, `situacao: Literal["aguardando_resposta","concluido","falhou"]`, `pendencia: Pendencia | None`, `pedido: dict | None`, `acessos: dict | None` with `criados`/`revogados` lists), `Pendencia` (`id: str`, `tipo: Literal["dado_faltante","aprovacao"]`, `mensagem: str`, plus optional `gestor`/`acessos_sensiveis` fields used only for `aprovacao`), `PedidoExtraido` (`tipo: Literal["admissao","desligamento"]`, `pessoa: str`, `time: str | None`, `cargo: str | None`, `nivel: str | None`). No test required beyond import — these are pinned by Task 11's route tests.

- [ ] **Step 8: Commit**

```bash
git add esteira/politica.py esteira/esquemas.py testes_esteira/test_politica.py
git commit -m "feat: compute policy access sets and email rule in code"
```

---

### Task 3: Cliente MCP do diretório

**Files:**
- Create: `esteira/diretorio.py`
- Test: `testes_esteira/test_diretorio.py`, `testes_esteira/conftest.py`

**Interfaces:**
- Consumes: nothing from earlier tasks.
- Produces:
  - `diretorio.listar_times() -> list[dict]`
  - `diretorio.consultar_time(nome_ou_id: str) -> dict | None` (`None` when `encontrado` is `False`)
  - `diretorio.listar_cargos() -> dict` (`{"cargos": [...], "niveis": [...]}`)
  - `diretorio.consultar_colaborador(nome_ou_email: str) -> dict | None`
  - `diretorio.gestor_do_time(time_id: str) -> dict | None` (`{"nome": ..., "email": ...}`, derived from `consultar_time`)
  - All functions use a module-level async MCP `streamablehttp_client` session against `http://localhost:8765/mcp` (URL from `esteira/config.py`).

**Files:**
- Create also: `esteira/config.py` (env-driven constants: `GOOGLE_API_KEY`, `MODELO_EXTRACAO`, `URL_MCP_DIRETORIO`, `URL_SISTEMAS`, `CAMINHO_DB`)

- [ ] **Step 1: Write `testes_esteira/conftest.py`**

A session-scoped fixture `nimbus_diretorio` that starts `uv run nimbus-diretorio` as a subprocess (test-only use of the nimbus script, not an import), polls `http://localhost:8765/mcp` until it accepts connections or times out after 10s, yields, then terminates it. A matching `nimbus_sistemas` fixture for Task 4+ reusing the same pattern against `http://localhost:8100`, calling `POST /admin/reset` before each test via a function-scoped fixture that depends on it.

- [ ] **Step 2: Write failing tests**

```python
async def test_consultar_time_por_nome_com_acento(nimbus_diretorio):
    time = await consultar_time("Dados")
    assert time["id"] == "dados"

async def test_consultar_time_inexistente(nimbus_diretorio):
    assert await consultar_time("Jurídico") is None

async def test_gestor_do_time_risco(nimbus_diretorio):
    gestor = await gestor_do_time("risco")
    assert gestor == {"nome": "Otávio Lins", "email": "otavio.lins@nimbus.dev"}

async def test_consultar_colaborador_por_email(nimbus_diretorio):
    colaborador = await consultar_colaborador("marcos.vieira@nimbus.dev")
    assert colaborador["time"] == "pagamentos"
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `uv run pytest testes_esteira/test_diretorio.py -v`
Expected: FAIL — module not defined.

- [ ] **Step 4: Implement `esteira/config.py` and `esteira/diretorio.py`**

Use the `mcp` package's `streamablehttp_client` + `ClientSession`, calling tools by name (`listar_times`, `consultar_time`, `listar_cargos`, `consultar_colaborador`) exactly as named in `nimbus/diretorio_mcp.py`, opening and closing the session per call (simplest correct option; revisit only if the spike in Task 1 showed a persistent-session pattern is required).

- [ ] **Step 5: Run tests to verify they pass**

Run: `uv run pytest testes_esteira/test_diretorio.py -v`
Expected: PASS

- [ ] **Step 6: Confirm the query log**

Run: `cat var/diretorio-consultas.log` (or `Get-Content`) after the test run.
Expected: one line per MCP call made above, proving `var/diretorio-consultas.log` populates through this client, satisfying the "consultas aparecem no log" acceptance item.

- [ ] **Step 7: Commit**

```bash
git add esteira/config.py esteira/diretorio.py testes_esteira/conftest.py testes_esteira/test_diretorio.py
git commit -m "feat: query the Nimbus directory exclusively through MCP"
```

---

### Task 4: Clientes idempotentes dos sistemas

**Files:**
- Create: `esteira/sistemas/cliente.py`, `esteira/sistemas/email.py`, `esteira/sistemas/github.py`, `esteira/sistemas/chat.py`, `esteira/sistemas/nuvem.py`
- Test: `testes_esteira/test_sistemas_cliente.py`

**Interfaces:**
- Consumes: `esteira.config.URL_SISTEMAS`.
- Produces (each returns an `Efeito` literal `"criado" | "ja_existia" | "removido" | "nao_encontrado"` — `"duplicado"` must never be a possible return value by construction):
  - `email.criar_conta(email: str) -> Efeito`, `email.remover_conta(email: str) -> Efeito`
  - `github.adicionar_membro(time: str, email: str) -> Efeito`, `github.remover_membro(time: str, email: str) -> Efeito`
  - `chat.adicionar_membro(canal: str, email: str, chave_idempotencia: str) -> Efeito`, `chat.remover_membro(canal: str, email: str) -> Efeito`
  - `nuvem.atribuir_papel(email: str, papel: str) -> Efeito`, `nuvem.remover_atribuicoes(email: str, papel: str) -> Efeito` (removes **every** matching assignment id), `nuvem.listar_papeis(email: str) -> list[dict]`
  - `cliente.chamar_com_retry(fn: Callable[[], Awaitable[httpx.Response]], tentativas: int = 5) -> httpx.Response` — retries only on `httpx.HTTPError`/network error or `503`, exponential backoff capped, never retries on a response it already has (2xx/409/404/504 are terminal — 504 from `grava_e_falha` means the write happened, so the caller must re-check state, not blind-retry the same POST)
  - `chat.chave_idempotencia(pedido_id: str, canal: str, email: str) -> str` → `sha256(f"{pedido_id}|{canal}|{email}")`.

- [ ] **Step 1: Write failing tests for email and github (straightforward idempotency)**

```python
async def test_criar_conta_duas_vezes_e_idempotente(nimbus_sistemas):
    assert await email.criar_conta("carla.mendes@nimbus.dev") == "criado"
    assert await email.criar_conta("carla.mendes@nimbus.dev") == "ja_existia"

async def test_adicionar_membro_github_duas_vezes(nimbus_sistemas):
    assert await github.adicionar_membro("risco", "carla.mendes@nimbus.dev") == "criado"
    assert await github.adicionar_membro("risco", "carla.mendes@nimbus.dev") == "ja_existia"
```

- [ ] **Step 2: Run, implement `cliente.py` + `email.py` + `github.py`, run again**

Run: `uv run pytest testes_esteira/test_sistemas_cliente.py -k "email or github" -v` (FAIL then PASS).

- [ ] **Step 3: Write failing test for chat idempotency key reuse**

```python
async def test_chat_mesma_chave_nao_duplica(nimbus_sistemas):
    chave = chat.chave_idempotencia("pedido-1", "risco", "carla.mendes@nimbus.dev")
    assert await chat.adicionar_membro("risco", "carla.mendes@nimbus.dev", chave) == "criado"
    assert await chat.adicionar_membro("risco", "carla.mendes@nimbus.dev", chave) == "ja_existia"
    registros = (await httpx.AsyncClient().get(f"{URL_SISTEMAS}/chat/canais/risco/membros")).json()["registros"]
    assert len(registros) == 1
```

- [ ] **Step 4: Run, implement `chat.py`, run again**

Run: `uv run pytest testes_esteira/test_sistemas_cliente.py -k chat -v` (FAIL then PASS).

- [ ] **Step 5: Write failing test for the nuvem pre-check-before-retry rule (Review Focus item 3)**

```python
async def test_nuvem_grava_e_falha_nao_duplica(nimbus_sistemas):
    await admin_configurar_falhas({"nuvem": {"modo": "grava_e_falha", "vezes": 1}})
    efeito = await nuvem.atribuir_papel("carla.mendes@nimbus.dev", "risco-leitura")
    assert efeito == "criado"
    papeis = await nuvem.listar_papeis("carla.mendes@nimbus.dev")
    assert len(papeis) == 1

async def test_remover_atribuicoes_remove_todas_ocorrencias(nimbus_sistemas):
    # seed two assignments of the same role (simulating a pre-existing duplicate)
    await raw_post_nuvem("carla.mendes@nimbus.dev", "risco-leitura")
    await raw_post_nuvem("carla.mendes@nimbus.dev", "risco-leitura")
    assert await nuvem.remover_atribuicoes("carla.mendes@nimbus.dev", "risco-leitura") == "removido"
    assert await nuvem.listar_papeis("carla.mendes@nimbus.dev") == []
```

- [ ] **Step 6: Run, implement `nuvem.py` (atribuir_papel does `GET /nuvem/papeis?email=` first and skips the POST if `(email, papel)` is already present; on a `504` from `grava_e_falha`, treat it as "may have written" and re-check via GET before any retry, never blind-retry the POST), run again**

Run: `uv run pytest testes_esteira/test_sistemas_cliente.py -k nuvem -v` (FAIL then PASS).

- [ ] **Step 7: Full-file verification against the registry**

Run: `uv run pytest testes_esteira/test_sistemas_cliente.py -v`, then call `GET /admin/registro` once more in a final assertion across the whole test file (e.g. a module-level teardown or one extra test) and assert no entry has `"efeito": "duplicado"`.

- [ ] **Step 8: Commit**

```bash
git add esteira/sistemas testes_esteira/test_sistemas_cliente.py
git commit -m "feat: idempotent clients for email, github, chat and nuvem"
```

---

### Task 5: Persistência (sessões, pedidos, trilha)

**Files:**
- Create: `esteira/persistencia/sessoes.py`, `esteira/persistencia/pedidos.py`, `esteira/persistencia/trilha.py`
- Test: `testes_esteira/test_persistencia.py`

**Interfaces:**
- Produces:
  - `sessoes.criar_servico_sessao() -> DatabaseSessionService` pointed at `sqlite+aiosqlite:///{CAMINHO_DB}`
  - `pedidos.criar_pedido(pedido_id: str, session_id: str) -> None`
  - `pedidos.atualizar_situacao(pedido_id: str, situacao: str, pedido: dict | None, acessos: dict | None) -> None`
  - `pedidos.abrir_pendencia(pedido_id: str, pendencia: dict) -> None`
  - `pedidos.responder_pendencia(pedido_id: str, pendencia_id: str) -> bool` → `False` if that pendency is missing or already closed (caller maps to 409), else marks it closed and returns `True`
  - `pedidos.obter_pedido(pedido_id: str) -> dict | None` → the 5-field contract shape, or `None` if unknown (caller maps to 404)
  - `trilha.registrar(pedido_id: str, etapa: str, detalhe: dict) -> None` (stamps its own `horario`)
  - `trilha.listar(pedido_id: str) -> list[dict]` in insertion order

- [ ] **Step 1: Write failing tests for pedidos round-trip and restart simulation**

```python
def test_criar_e_consultar_pedido(tmp_path, db_pedidos):
    criar_pedido("p1", "s1")
    atualizar_situacao("p1", "aguardando_resposta", None, None)
    abrir_pendencia("p1", {"id": "q1", "tipo": "dado_faltante", "mensagem": "Qual é o time?"})
    pedido = obter_pedido("p1")
    assert pedido["situacao"] == "aguardando_resposta"
    assert pedido["pendencia"]["id"] == "q1"

def test_responder_pendencia_inexistente_retorna_false(db_pedidos):
    criar_pedido("p2", "s2")
    assert responder_pendencia("p2", "nao-existe") is False

def test_responder_pendencia_duas_vezes_retorna_false_na_segunda(db_pedidos):
    criar_pedido("p3", "s3")
    abrir_pendencia("p3", {"id": "q1", "tipo": "aprovacao", "mensagem": "..."})
    assert responder_pendencia("p3", "q1") is True
    assert responder_pendencia("p3", "q1") is False

def test_pedido_sobrevive_a_reabertura_da_conexao(tmp_path):
    caminho = tmp_path / "esteira.db"
    inicializar(caminho)
    criar_pedido("p4", "s4")
    abrir_pendencia("p4", {"id": "q1", "tipo": "aprovacao", "mensagem": "..."})
    reconectar(caminho)  # simulates API restart: new connection, same file
    assert obter_pedido("p4")["pendencia"]["id"] == "q1"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest testes_esteira/test_persistencia.py -v`
Expected: FAIL — module not defined.

- [ ] **Step 3: Implement `pedidos.py`**

Two SQLite tables (`pedidos`: `pedido_id` PK, `session_id`, `situacao`, `pedido_json`, `acessos_json`; `pendencias`: `pedido_id`, `pendencia_id`, `tipo`, `mensagem`, `extra_json`, `respondida` bool), using the stdlib `sqlite3` with `check_same_thread=False` or `aiosqlite` to match whatever Task 1's spike confirmed for the session service, opened at `esteira.config.CAMINHO_DB` (default `var/esteira.db`) with `CREATE TABLE IF NOT EXISTS`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest testes_esteira/test_persistencia.py -v`
Expected: PASS

- [ ] **Step 5: Write failing test for trilha ordering and persistence**

```python
def test_trilha_mantem_ordem_e_sobrevive_a_reconexao(tmp_path):
    caminho = tmp_path / "esteira.db"
    inicializar(caminho)
    registrar("p1", "pedido_extraido", {"pessoa": "Carla Mendes"})
    registrar("p1", "chamada_sistema", {"sistema": "email", "efeito": "criado"})
    reconectar(caminho)
    trilha = listar("p1")
    assert [e["etapa"] for e in trilha] == ["pedido_extraido", "chamada_sistema"]
```

- [ ] **Step 6: Run, implement `trilha.py`, run again**

Run: `uv run pytest testes_esteira/test_persistencia.py -v` (FAIL then PASS).

- [ ] **Step 7: Wire `sessoes.py`**

Implement `criar_servico_sessao()` per Task 1's confirmed `DatabaseSessionService` usage; no new test beyond an import/instantiation smoke check (its behavior is exercised end-to-end in Task 13).

- [ ] **Step 8: Commit**

```bash
git add esteira/persistencia testes_esteira/test_persistencia.py
git commit -m "feat: persist pedidos, pendencias and trilha across restarts"
```

---

### Task 6: Agente extrator

**Files:**
- Create: `esteira/agente/extrator.py`
- Test: `testes_esteira/test_extrator.py`

**Interfaces:**
- Consumes: `esteira.esquemas.PedidoExtraido`, `esteira.diretorio.listar_times`, `esteira.diretorio.listar_cargos`.
- Produces: `extrator.montar_agente(times: list[dict], cargos: dict) -> LlmAgent` (prompt lists valid team/role/level names so the model never invents one), `extrator.interpretar_saida(bruto: dict) -> PedidoExtraido` (pure function: validates/coerces the model's raw structured output into the schema, independent of the LLM call so it's unit-testable).

- [ ] **Step 1: Write failing tests for `interpretar_saida` (no LLM call, pure function)**

```python
def test_interpreta_pedido_completo():
    pedido = interpretar_saida({"tipo": "admissao", "pessoa": "Carla Mendes", "time": "risco", "cargo": "engenheiro-de-software", "nivel": "pleno"})
    assert pedido.time == "risco"

def test_interpreta_pedido_sem_time_fica_none():
    pedido = interpretar_saida({"tipo": "admissao", "pessoa": "Rodrigo Salles", "time": None, "cargo": "analista-de-produto", "nivel": "pleno"})
    assert pedido.time is None

def test_interpreta_desligamento_sem_campos_extras():
    pedido = interpretar_saida({"tipo": "desligamento", "pessoa": "Marcos Vieira"})
    assert pedido.tipo == "desligamento" and pedido.time is None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest testes_esteira/test_extrator.py -v`
Expected: FAIL — module not defined.

- [ ] **Step 3: Implement `interpretar_saida` and `montar_agente`**

`montar_agente` builds an `LlmAgent` (model = `esteira.config.MODELO_EXTRACAO`) with `output_schema=PedidoExtraido`-compatible config per Task 1's confirmed ADK 2.2.0 API, and a system prompt (in Portuguese) instructing it to leave a field `null` rather than guess, and listing the real team/role/level names passed in — never hard-coded.

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest testes_esteira/test_extrator.py -v`
Expected: PASS

- [ ] **Step 5: Manual smoke check with the real model (not part of the automated suite)**

Run a short ad-hoc script (or an interactive `uv run python -c`) calling the real agent with `"Admissão do Rodrigo Salles como analista de produto pleno, começa semana que vem."` and confirm the model returns `time: null` rather than guessing. Note the observed latency for the README's "Dicas finais" follow-up. This step has no automated assertion — record the observed output in the task's PR/commit description.

- [ ] **Step 6: Commit**

```bash
git add esteira/agente testes_esteira/test_extrator.py
git commit -m "feat: add the request-extraction LLM agent"
```

---

### Task 7: Grafo — validação e laço de dado faltante

**Files:**
- Create: `esteira/fluxo/nos_validacao.py`
- Test: `testes_esteira/test_nos_validacao.py`

**Interfaces:**
- Consumes: `esteira.esquemas.PedidoExtraido`, `esteira.diretorio.consultar_time`, `consultar_colaborador`, `listar_cargos` (all awaited through a passed-in client object or module import — tests substitute fakes via monkeypatch), `esteira.politica` (none directly; policy math happens in Task 8).
- Produces:
  - `nos_validacao.validar(pedido: PedidoExtraido) -> ResultadoValidacao` where `ResultadoValidacao` is either `Valido(pedido: PedidoExtraido)` or `PrecisaPerguntar(mensagem: str)` — a dataclass union (or a single dataclass with an `ok: bool` flag), used by the node wrapper to decide whether to `yield RequestInput(tipo="dado_faltante", ...)` or continue.
  - Validation rules: `tipo` and `pessoa` always required; for `admissao`, `time`/`cargo`/`nivel` required and must resolve via MCP (`consultar_time`, membership in `listar_cargos()["cargos"]`/`["niveis"]`); for `desligamento`, `pessoa` must resolve via `consultar_colaborador` and be `situacao == "ativo"`.

- [ ] **Step 1: Write failing tests (monkeypatching the diretorio client)**

```python
async def test_admissao_sem_time_pede_dado_faltante(monkeypatch):
    pedido = PedidoExtraido(tipo="admissao", pessoa="Rodrigo Salles", time=None, cargo="analista-de-produto", nivel="pleno")
    resultado = await validar(pedido)
    assert isinstance(resultado, PrecisaPerguntar)
    assert "time" in resultado.mensagem.lower()

async def test_admissao_com_time_inexistente_pede_de_novo(monkeypatch):
    monkeypatch.setattr(diretorio, "consultar_time", fake_retorna_none)
    pedido = PedidoExtraido(tipo="admissao", pessoa="Rodrigo Salles", time="Jurídico", cargo="analista-de-produto", nivel="pleno")
    resultado = await validar(pedido)
    assert isinstance(resultado, PrecisaPerguntar)

async def test_admissao_completa_e_valida(monkeypatch):
    monkeypatch.setattr(diretorio, "consultar_time", fake_retorna_dados)
    pedido = PedidoExtraido(tipo="admissao", pessoa="Carla Mendes", time="risco", cargo="engenheiro-de-software", nivel="pleno")
    resultado = await validar(pedido)
    assert isinstance(resultado, Valido)

async def test_desligamento_de_pessoa_inativa_pede_dado_faltante(monkeypatch):
    monkeypatch.setattr(diretorio, "consultar_colaborador", fake_retorna_inativo)
    resultado = await validar(PedidoExtraido(tipo="desligamento", pessoa="Alguem Desligado"))
    assert isinstance(resultado, PrecisaPerguntar)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest testes_esteira/test_nos_validacao.py -v`
Expected: FAIL — module not defined.

- [ ] **Step 3: Implement `validar`**

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest testes_esteira/test_nos_validacao.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add esteira/fluxo/nos_validacao.py testes_esteira/test_nos_validacao.py
git commit -m "feat: validate extracted requests against the live directory"
```

---

### Task 8: Grafo — admissão (fan-out paralelo + pausa de aprovação)

**Files:**
- Create: `esteira/fluxo/nos_admissao.py`
- Test: `testes_esteira/test_nos_admissao.py` (integration, uses `nimbus_sistemas` + `nimbus_diretorio` fixtures)

**Interfaces:**
- Consumes: `esteira.politica.calcular_acessos`, `separar_sensiveis`, `montar_email`; `esteira.sistemas.{email,github,chat,nuvem}`; `esteira.diretorio.gestor_do_time`; the `ctx.run_node(..., use_sub_branch=True)` + `asyncio.gather` pattern confirmed in Task 1.
- Produces:
  - `nos_admissao.provisionar(pedido_id: str, email: str, acessos: Acessos) -> list[ItemCriado]` — fans out one task per system (email/github/chat/nuvem), each system's own calls still run sequentially if it has >1 resource (e.g. two github teams), joins via `asyncio.gather`, returns the flat list of created items.
  - `nos_admissao.no_aprovacao(time_id: str, sensiveis: Acessos) -> RequestInput` — builds the pause payload naming the manager (via `gestor_do_time`) and listing the sensitive items.
  - `nos_admissao.executar_admissao(...)` — the node wired into the graph: policy → provision non-sensitive (parallel) → if sensitive accesses exist, pause for approval → on approval, provision sensitive (parallel); on refusal, finish without them.

- [ ] **Step 1: Write failing integration test for parallel provisioning + overlap**

```python
async def test_provisiona_quatro_sistemas_em_paralelo(nimbus_sistemas):
    acessos = calcular_acessos(carregar_politica(), "risco", "pleno")
    await provisionar("pedido-x", "carla.mendes@nimbus.dev", acessos)
    registro = await obter_registro()  # GET /admin/registro
    chamadas = [c for c in registro if c["corpo"] and "carla.mendes" in json.dumps(c["corpo"])]
    sistemas_distintos = {c["sistema"] for c in chamadas}
    assert len(sistemas_distintos) >= 2
    intervalos = [(c["sistema"], c["inicio"], c["fim"]) for c in chamadas]
    assert ha_sobreposicao(intervalos)  # helper: any two different-system intervals overlap
```

- [ ] **Step 2: Run, implement `provisionar`, run again**

Run: `uv run pytest testes_esteira/test_nos_admissao.py -k paralelo -v` (FAIL then PASS).

- [ ] **Step 3: Write failing test for the aprovacao payload**

```python
async def test_no_aprovacao_nomeia_gestor(nimbus_diretorio):
    sensiveis = {"times_github": ["infraestrutura"], "canais": [], "papeis_nuvem": ["deploy-producao"], "email": False}
    pedido_input = await no_aprovacao("plataforma", sensiveis)
    assert pedido_input.payload["gestor"]["nome"] == "Sofia Arantes"
    assert "infraestrutura" in str(pedido_input.payload["acessos_sensiveis"])
```

- [ ] **Step 4: Run, implement `no_aprovacao`, run again**

Run: `uv run pytest testes_esteira/test_nos_admissao.py -k aprovacao -v` (FAIL then PASS).

- [ ] **Step 5: Write failing test for full admissão with refusal (no sensitive items created)**

```python
async def test_admissao_com_recusa_nao_cria_sensiveis(nimbus_sistemas, nimbus_diretorio):
    resultado = await executar_admissao_ate_pausa("pedido-y", "Beatriz Nunes", "plataforma", "engenheiro-de-software", "senior")
    assert resultado.pendencia.tipo == "aprovacao"
    await responder_aprovacao(resultado, aprovado=False)
    estado = await obter_estado("beatriz.nunes@nimbus.dev")
    assert "infraestrutura" not in estado["times_github"]
    assert not any(p["papel"] == "deploy-producao" for p in estado["papeis_nuvem"])
```

- [ ] **Step 6: Run, implement `executar_admissao`, run again**

Run: `uv run pytest testes_esteira/test_nos_admissao.py -v` (FAIL then PASS, full file green).

- [ ] **Step 7: Commit**

```bash
git add esteira/fluxo/nos_admissao.py testes_esteira/test_nos_admissao.py
git commit -m "feat: parallel four-system admission with manager approval pause"
```

---

### Task 9: Grafo — desligamento (revogação sem sobra)

**Files:**
- Create: `esteira/fluxo/nos_desligamento.py`
- Test: `testes_esteira/test_nos_desligamento.py` (integration)

**Interfaces:**
- Consumes: `esteira.politica.carregar_politica` (for the full union of possible teams/channels/roles across the whole policy, not just the person's own team — Global Constraint "offboarding removes every team/channel/cloud-role assignment"), `esteira.sistemas.{email,github,chat,nuvem}`, `esteira.diretorio.consultar_colaborador`.
- Produces:
  - `nos_desligamento.levantar_estado(email: str) -> EstadoAtual` — `GET`s every system for this email: email account presence, all github teams (from the full policy union) the person is in, all chat channels (same union) with any registro, all cloud role ids from `nuvem.listar_papeis(email)`.
  - `nos_desligamento.revogar(email: str, estado: EstadoAtual) -> list[ItemRevogado]` — fans out one removal call per found resource, joined via `asyncio.gather`.
  - `nos_desligamento.executar_desligamento(email: str) -> list[ItemRevogado]` — loops `levantar_estado` → `revogar` until `levantar_estado` comes back empty (bounded retries, since a mid-loop system failure may leave something to clean up next pass).

- [ ] **Step 1: Write failing test for full revocation without touching others**

```python
async def test_desligamento_remove_tudo_e_preserva_terceiros(nimbus_sistemas):
    await executar_desligamento("marcos.vieira@nimbus.dev")
    estado_marcos = await obter_estado("marcos.vieira@nimbus.dev")
    assert estado_marcos == {"email": False, "times_github": [], "canais": [], "papeis_nuvem": []}
    estado_priscila = await obter_estado("priscila.alencar@nimbus.dev")
    assert estado_priscila["email"] is True  # untouched
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest testes_esteira/test_nos_desligamento.py -v`
Expected: FAIL — module not defined.

- [ ] **Step 3: Implement `levantar_estado`, `revogar`, `executar_desligamento`**

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest testes_esteira/test_nos_desligamento.py -v`
Expected: PASS

- [ ] **Step 5: Write failing test for the drain-until-empty loop under fault (Review Focus item ties to Task 13, but a focused unit here)**

```python
async def test_desligamento_insiste_com_email_indisponivel(nimbus_sistemas):
    await admin_configurar_falhas({"email": {"modo": "indisponivel", "vezes": 2}})
    await executar_desligamento("priscila.alencar@nimbus.dev")
    assert (await obter_estado("priscila.alencar@nimbus.dev"))["email"] is False
```

- [ ] **Step 6: Run, confirm the retry/backoff from `sistemas.cliente` already covers this, run again**

Run: `uv run pytest testes_esteira/test_nos_desligamento.py -v` (should PASS without new code if Task 4's retry helper is used consistently; if not, add the missing retry call here).

- [ ] **Step 7: Commit**

```bash
git add esteira/fluxo/nos_desligamento.py testes_esteira/test_nos_desligamento.py
git commit -m "feat: offboarding drains every system until nothing remains"
```

---

### Task 10: Montagem do grafo raiz

**Files:**
- Create: `esteira/fluxo/grafo.py`
- Test: covered by Task 11's route tests (this task has no isolated test file — its only job is wiring, and wiring is only meaningfully testable through the API)

**Interfaces:**
- Consumes: `esteira.agente.extrator.montar_agente`, `esteira.fluxo.nos_validacao.validar`, `esteira.fluxo.nos_admissao.executar_admissao`, `esteira.fluxo.nos_desligamento.executar_desligamento`, `esteira.plugins.trilha_plugin` (Task 12 — if Task 12 isn't done yet when this task runs, stub a no-op plugin and revisit).
- Produces: `grafo.montar_workflow() -> Workflow` — the root graph: `START → preparar_contexto → agente_extrator → validar (loop on PrecisaPerguntar) → roteador(tipo) → {executar_admissao | executar_desligamento}`, per the design doc's diagram.

- [ ] **Step 1: Implement `montar_workflow`**

Wire the nodes per the diagram in the design doc, using the routing mechanism confirmed in Task 1 (`Event(route=...)` or equivalent) to branch on `pedido.tipo`.

- [ ] **Step 2: Smoke-test by hand**

Run: a short `uv run python -c` snippet that builds the workflow and asserts it constructs without raising (catches wiring typos before Task 11 depends on it).

- [ ] **Step 3: Commit**

```bash
git add esteira/fluxo/grafo.py
git commit -m "feat: assemble the root admission/offboarding workflow graph"
```

---

### Task 11: API

**Files:**
- Create: `esteira/api.py`, `esteira/__main__.py`
- Test: `testes_esteira/test_api.py`

**Interfaces:**
- Consumes: `esteira.fluxo.grafo.montar_workflow`, `esteira.persistencia.pedidos.*`, `esteira.persistencia.trilha.listar`, `esteira.persistencia.sessoes.criar_servico_sessao`.
- Produces: FastAPI `app` with routes `POST /pedidos`, `POST /pedidos/{pedido_id}/respostas`, `GET /pedidos/{pedido_id}`, `GET /pedidos/{pedido_id}/trilha`, matching the contract's status codes (`201`, `200`, `404`, `409`) and field names exactly.

- [ ] **Step 1: Write failing tests for the contract's edge cases (Review Focus items 1, 2, 5)**

```python
def test_get_pedido_inexistente_e_404(cliente_api):
    resposta = cliente_api.get("/pedidos/nao-existe")
    assert resposta.status_code == 404

def test_trilha_de_pedido_inexistente_e_404(cliente_api):
    assert cliente_api.get("/pedidos/nao-existe/trilha").status_code == 404

def test_responder_pendencia_com_id_errado_e_409(cliente_api, pedido_aguardando):
    resposta = cliente_api.post(f"/pedidos/{pedido_aguardando}/respostas", json={"pendencia_id": "errado", "resposta": {"texto": "x"}})
    assert resposta.status_code == 409

def test_responder_pendencia_duas_vezes_e_409_na_segunda(cliente_api, pedido_aguardando_pendencia):
    pedido_id, pendencia_id = pedido_aguardando_pendencia
    primeira = cliente_api.post(f"/pedidos/{pedido_id}/respostas", json={"pendencia_id": pendencia_id, "resposta": {"aprovado": True}})
    assert primeira.status_code == 200
    segunda = cliente_api.post(f"/pedidos/{pedido_id}/respostas", json={"pendencia_id": pendencia_id, "resposta": {"aprovado": True}})
    assert segunda.status_code == 409

def test_post_pedidos_devolve_201_com_cinco_campos(cliente_api):
    resposta = cliente_api.post("/pedidos", json={"texto": "Admissão do Rodrigo Salles como analista de produto pleno, começa semana que vem"})
    assert resposta.status_code == 201
    corpo = resposta.json()
    assert set(corpo) == {"pedido_id", "situacao", "pendencia", "pedido", "acessos"}
```

`cliente_api`, `pedido_aguardando`, `pedido_aguardando_pendencia` are fixtures in `testes_esteira/conftest.py` built on a real (not mocked) workflow run against the live `nimbus-sistemas`/`nimbus-diretorio` services and the real LLM — these tests are slower and require `GOOGLE_API_KEY`; mark them `@pytest.mark.integration` so the fast suite can skip them with `-m "not integration"`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest testes_esteira/test_api.py -v`
Expected: FAIL — module not defined.

- [ ] **Step 3: Implement `esteira/api.py` and `esteira/__main__.py`**

Each route: `POST /pedidos` creates a pedido row, starts the `Runner`, runs until the workflow finishes or pauses on a `RequestInput`, persists the result, returns the 5-field object with `201`. `POST /pedidos/{id}/respostas` calls `pedidos.responder_pendencia`; `False` → `409`; unknown `pedido_id` → `404` (checked first); otherwise resumes the `Runner` with the matching function-response (per Task 1's confirmed resume call) and persists the new state. `GET /pedidos/{id}` and `GET /pedidos/{id}/trilha` read straight from `persistencia`. `__main__.py` loads `.env` (`python-dotenv`) and runs `uvicorn.run(app, host="0.0.0.0", port=8000)`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest testes_esteira/test_api.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add esteira/api.py esteira/__main__.py testes_esteira/test_api.py
git commit -m "feat: expose the pedidos API matching the evaluator contract"
```

---

### Task 12: Trilha plugin

**Files:**
- Create: `esteira/plugins/trilha_plugin.py`
- Modify: `esteira/fluxo/grafo.py` (register the plugin), `esteira/api.py` (explicit `trilha.registrar` calls for the extracted request and the manager decision, per the enunciado's warning that "a saída de um agente não chega ao plugin como saída de nó")
- Test: covered by Task 13's end-to-end trail assertions (no new isolated test file — the plugin's only observable behavior is trail content, already exercised there)

**Interfaces:**
- Consumes: `esteira.persistencia.trilha.registrar`.
- Produces: `trilha_plugin.CriarPluginTrilha(pedido_id: str) -> BasePlugin`-compatible object hooking node-start/node-end events to call `trilha.registrar(pedido_id, etapa=node_name, detalhe={...})`; `esteira/api.py` additionally calls `trilha.registrar` directly right after the extractor agent produces `PedidoExtraido` and right after a manager decision is recorded, so those two facts are guaranteed present even if the plugin's node-output visibility is incomplete.

- [ ] **Step 1: Implement the plugin and the two explicit call sites**

- [ ] **Step 2: Manual check**

Run one admission end-to-end (reusing a Task 11 integration test or a quick manual `POST /pedidos`), then `GET /pedidos/{id}/trilha`, and confirm the structured request, the system calls, and (if applicable) the manager decision all appear.

- [ ] **Step 3: Commit**

```bash
git add esteira/plugins esteira/fluxo/grafo.py esteira/api.py
git commit -m "feat: record the audit trail via plugin plus explicit checkpoints"
```

---

### Task 13: Cenário de ponta a ponta com falhas injetadas

**Files:**
- Test: `testes_esteira/test_fim_a_fim.py`

**Interfaces:**
- Consumes: the full stack (Tasks 1–12) through the FastAPI `TestClient`/real server.

- [ ] **Step 1: Write the failing integration test for Garantia 3 (step 8 of the enunciado)**

```python
@pytest.mark.integration
async def test_admissao_conclui_sob_falhas_sem_duplicar(nimbus_sistemas, nimbus_diretorio, cliente_api):
    await admin_configurar_falhas({"chat": {"modo": "indisponivel", "vezes": 3}, "nuvem": {"modo": "grava_e_falha", "vezes": 1}})
    resposta = cliente_api.post("/pedidos", json={"texto": "Admissão da Renata Duarte, analista de produto júnior no time de Pagamentos."})
    pedido = aguardar_conclusao(cliente_api, resposta.json()["pedido_id"])
    assert pedido["situacao"] == "concluido"
    registro = await obter_registro()
    assert not any(c["efeito"] == "duplicado" for c in registro)
    estado = await obter_estado("renata.duarte@nimbus.dev")
    assert all(c["registros"] == 1 for c in estado["canais"])
    assert all(p["atribuicoes"] == 1 for p in estado["papeis_nuvem"])
```

- [ ] **Step 2: Write the failing test for Garantia 2's restart survival (step 7)**

```python
@pytest.mark.integration
def test_pendencia_sobrevive_a_reinicio_do_processo(servidor_api_subprocesso, nimbus_sistemas, nimbus_diretorio):
    resposta = httpx.post(f"{BASE}/pedidos", json={"texto": "Admissão do Tiago Prado, engenheiro de software sênior no time de Plataforma."})
    pedido_id = resposta.json()["pedido_id"]
    servidor_api_subprocesso.reiniciar()
    pedido = httpx.get(f"{BASE}/pedidos/{pedido_id}").json()
    assert pedido["pendencia"]["tipo"] == "aprovacao"
    pendencia_id = pedido["pendencia"]["id"]
    primeira = httpx.post(f"{BASE}/pedidos/{pedido_id}/respostas", json={"pendencia_id": pendencia_id, "resposta": {"aprovado": True}})
    assert primeira.status_code == 200
    segunda = httpx.post(f"{BASE}/pedidos/{pedido_id}/respostas", json={"pendencia_id": pendencia_id, "resposta": {"aprovado": True}})
    assert segunda.status_code == 409
```

`servidor_api_subprocesso` is a new `conftest.py` fixture that runs `uv run python -m esteira` as a real subprocess (so an actual process restart can happen) and exposes a `.reiniciar()` method (SIGTERM/Ctrl+C equivalent, then relaunch, poll until `GET /pedidos/{pedido_id}` responds).

- [ ] **Step 3: Run tests to verify they fail, then run the stack and fix whatever breaks until both pass**

Run: `uv run pytest testes_esteira/test_fim_a_fim.py -v`
Expected: initial FAIL (fixtures missing), then PASS once implemented and any integration bugs surfaced by this test are fixed in the relevant Task 4/5/8/11 files.

- [ ] **Step 4: Commit**

```bash
git add testes_esteira/test_fim_a_fim.py testes_esteira/conftest.py
git commit -m "test: cover exactly-once provisioning and restart survival end to end"
```

---

### Task 14: Script do avaliador

**Files:**
- Create: `scripts/avaliador.py`

**Interfaces:**
- Consumes: the running API (`http://localhost:8000`) and `nimbus-sistemas`/`nimbus-verificar` via subprocess, exactly as a human following the README would.

- [ ] **Step 1: Implement `scripts/avaliador.py`**

A sequential script (not pytest — it narrates like the enunciado's "Fluxo do avaliador") that performs steps 1–11 verbatim: resets admin state, opens each of the described pedidos in order, answers pendencies with the exact texts from the enunciado, shells out to `uv run nimbus-verificar ...` after each admission/offboarding and asserts exit code `0`, fetches `/admin/registro` to check interval overlap and absence of `duplicado`, and prints a pass/fail line per step. Step 7's restart is manual: the script pauses with a printed instruction to Ctrl+C and relaunch the API, then waits for an Enter keypress before continuing.

- [ ] **Step 2: Run it against a freshly started stack**

Run: start `nimbus-sistemas`, `nimbus-diretorio`, and `uv run python -m esteira` in three terminals, then `uv run python scripts/avaliador.py`.
Expected: every step prints PASS; any FAIL names the exact acceptance-checklist line it corresponds to.

- [ ] **Step 3: Commit**

```bash
git add scripts/avaliador.py
git commit -m "chore: add a script that replays the evaluator's 12-step flow"
```

---

### Task 15: Entrega — .env.example, README final, .gitignore

**Files:**
- Create: `.env.example`
- Modify: `README.md` (full replacement), `.gitignore`

**Interfaces:**
- None — this is documentation and config, consumed only by a human.

- [ ] **Step 1: Write `.env.example`**

```
GOOGLE_API_KEY=
GOOGLE_GENAI_USE_VERTEXAI=
MODELO_EXTRACAO=
```

(names only, matching `esteira/config.py`'s actual env var names — update this list if Task 1–11 introduced any other env var).

- [ ] **Step 2: Add `.idea/` to `.gitignore`**

- [ ] **Step 3: Write the final `README.md`** with exactly three sections:
  - **Arquitetura** — the graph diagram from the design doc, one paragraph per node/agent explaining why it exists.
  - **Garantias** — one subsection per of the 5 guarantees plus the trail, each naming the exact file and function/line that implements it (e.g. "Garantia 3: `esteira/sistemas/nuvem.py:atribuir_papel` checks `GET /nuvem/papeis` before every write; `esteira/sistemas/chat.py:chave_idempotencia`...").
  - **Como rodar** — prerequisites, the `.env` variables, the two Nimbus commands, and `uv run python -m esteira`.
  - Also note any ADK framework limitation hit during Tasks 1–13 and how it was worked around, per the enunciado's instruction to document rather than abandon a guarantee.

- [ ] **Step 4: Full clean-clone rehearsal**

Run: clone the fork into a scratch directory, copy `.env.example` to `.env` and fill the real key, `uv sync`, start the three processes, run `scripts/avaliador.py`.
Expected: all steps PASS, confirming the README's own instructions are sufficient and complete.

- [ ] **Step 5: Final repository check**

Run: `git diff <commit-before-any-change> -- dados nimbus testes` (expect empty), `grep -rn "from nimbus\|^import nimbus" esteira scripts testes_esteira` (expect no matches), `git log --all -p -- .env` (expect no results), `git status` (expect `.env` and `var/` untracked/ignored).

- [ ] **Step 6: Commit**

```bash
git add .env.example README.md .gitignore
git commit -m "docs: replace the enunciado with the architecture, guarantees and run instructions"
```
