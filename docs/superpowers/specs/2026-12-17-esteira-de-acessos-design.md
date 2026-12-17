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
