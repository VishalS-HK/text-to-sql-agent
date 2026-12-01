# Plan: Text-to-SQL Agent with Follow-ups

## Context
A resume project: a conversational agent that turns plain-English questions into SQL, runs them safely on a real Postgres database, and handles follow-up questions ("now only for 2023", "break that down by month"). The user wants to **learn as we build**, so the work is split into small PRs: one branch per feature, **~200 LOC (±50) per PR**. Each PR is explained, then merged. Order: **backend → frontend → deployment**.

Decisions made so far: Python + FastAPI backend, Claude Haiku 5.5 (`claude-haiku-5-5`, chosen for low cost; the model is one setting, so it can be raised to Sonnet/Opus if evals call for it) via the Anthropic Python SDK, **PostgreSQL + Pagila** sample DB (in Docker), **Next.js + shadcn/ui** frontend, **public** GitHub repo `text-to-sql-agent` at `~/Developer/text-to-sql-agent`.

Agent approach: a **hand-written tool-use loop on the Messages API**. We host the loop ourselves, because the tools must reach our own database, and owning the loop is the main learning and interview value. (Anthropic Managed Agents could host the loop instead, but that hides the part we want to learn.)

## Tech stack
| Layer | Choice |
|---|---|
| LLM | Claude Haiku 5.5 `claude-haiku-5-5`, Anthropic Python SDK, tool use |
| Backend | Python 3.12, FastAPI, Pydantic, `uv` for packages |
| DB | PostgreSQL 16 + Pagila in Docker; SQLAlchemy to read the schema |
| SQL safety | `sqlglot` AST validation, a read-only DB role, `statement_timeout` |
| Memory | Per-session message history in SQLite |
| Quality | ruff, pytest, GitHub Actions CI |
| Frontend | Next.js (App Router, TypeScript), shadcn/ui, Tailwind, Recharts |
| Deploy | Docker; backend on Render or Fly.io; Postgres on Neon; frontend on Vercel |

## Repo layout (target)
```
text-to-sql-agent/
  backend/app/{config.py, db.py, schema.py, sql_guard.py, executor.py,
               llm.py, agent.py, tools.py, sessions.py, main.py}
  backend/tests/
  backend/evals/
  frontend/            (Next.js)
  docker/              (postgres init, pagila load)
  docs/PLAN.md         (this plan, committed in PR 1)
  .github/workflows/ci.yml
```

## How each PR is built
1. `git checkout -b feat/<name>` from an up-to-date `main`.
2. Implement in small steps and explain **what and why** while doing it.
3. Run `ruff` + `pytest` (and the app, when relevant).
4. Commit, push, open the PR with `gh pr create` (description: what, why, how to test).
5. Give a short walkthrough and **pause for your questions or go-ahead**, then squash-merge with `gh pr merge --squash --delete-branch`.
6. Pull `main` and start the next PR.

## PR roadmap

### Phase 0: Foundations
1. **chore/project-setup**: repo, `pyproject.toml` (uv), ruff, pytest, `.gitignore`, `.env.example`, README stub, `docs/PLAN.md`, CI workflow (lint + test).
2. **feat/database**: `docker-compose.yml` with Postgres, a Pagila load script, a read-only `agent_ro` role, `config.py` (pydantic-settings), `db.py` engine + connection test.

### Phase 1: Backend
3. **feat/schema-introspection**: `list_tables()` and `describe_table()` (columns, types, foreign keys, 3 sample rows) + tests.
4. **feat/sql-guard**: sqlglot checks: one statement, `SELECT`/`WITH` only, no DDL/DML, add `LIMIT` if missing. Table-driven tests.
5. **feat/sql-executor**: `run_sql()` in a read-only transaction with a timeout, capped result rows, errors returned as data (not raised) + tests.
6. **feat/llm-basics**: Anthropic client wrapper, system prompt, a single-shot question→SQL call (no tools yet) + a small CLI script. Teaches the basic API before adding the agent.
7. Split in two (over ~250 LOC together):
   - **7a feat/agent-tools**: tool schemas (`list_tables`, `describe_table`, `run_sql`, `strict: true`) and `run_tool()`, which never raises: failures go back to the model as `is_error` tool results so it can fix its own SQL.
   - **7b feat/agent-loop**: a manual loop (`stop_reason == "tool_use"` → run tools → send back `tool_result`s). `max_agent_steps` setting (default 8, overridable via `.env`); when reached, the turn ends with a clean "couldn't finish" message instead of an error. Prompt caching on tools + system prompt. System-prompt rule *ask or assume*: ask a clarifying question only when readings would give materially different results, otherwise state the assumption and answer. Tests with a mocked client: self-correction on SQL errors, parallel tool calls, step cap, a clarifying question ending the turn.
8. **feat/api**: FastAPI app with `POST /chat` and `GET /health`, request/response models, error handling, CORS.
9. **feat/sessions**: SQLite conversation store keyed by `session_id`, full history passed back each turn, so follow-ups edit the earlier query. `GET /sessions/{id}`. Multi-turn tests: a follow-up that changes the earlier query, and an answer to a clarifying question.
10. **feat/streaming**: an SSE endpoint that streams agent steps (thinking/progress, tool calls, SQL, rows, final answer).
11. **feat/observability**: structured logging, request IDs, token usage and cost per turn, how many retries each answer needed.
12. **feat/eval-harness**: a golden set of ~30 Pagila questions, including multi-turn follow-ups and a few deliberately ambiguous ones (does it ask or assume sensibly?), scored by execution accuracy (compare result sets, not SQL text). Outputs a report. Stretch goal: a Spider dev subset.

### Phase 2: Frontend
13. **feat/frontend-scaffold**: Next.js + Tailwind + shadcn, layout, typed API client, env config.
14. **feat/chat-ui**: message list, input box, call `/chat`, loading and error states.
15. **feat/stream-steps**: read the SSE stream and show agent steps live, plus a collapsible SQL panel with syntax highlighting.
16. **feat/results-view**: results table and an automatic chart (Recharts) when the result shape fits.
17. **feat/sessions-and-rerun**: sessions sidebar; edit-and-rerun SQL (adds a small backend `POST /sql/run` that goes through the same guard).

### Phase 3: Deployment
18. **feat/dockerize**: Dockerfiles for backend and frontend, a full-stack `docker-compose`.
19. **feat/deploy**: Neon Postgres with Pagila loaded, backend on Render/Fly, frontend on Vercel, CORS and env setup, **rate limiting + a daily request cap** so a public demo can't run up your Anthropic bill.
20. **docs/readme-polish**: architecture diagram, demo GIF, eval results, setup guide, resume bullet.

Numbers 1–20 are the expected order. A PR may be split if it grows past ~250 LOC.

## Prerequisites (checked in PR 1)
`git`, `gh` (logged in), Docker, `uv`, Node 20+, and an `ANTHROPIC_API_KEY` stored only in `.env`, which is gitignored and never committed because the repo is public.

## Verification
- Every PR: `uv run ruff check`, `uv run pytest`, and CI green before merging.
- After PR 9: `docker compose up`, `uv run fastapi dev`, then a 2-turn follow-up `curl` against `/chat` returns correct rows.
- After PR 12: the eval report shows execution accuracy.
- After PR 17: manual end-to-end test in the browser (ask, follow up, edit SQL, see the chart).
- After PR 19: the live URLs work and the rate limit triggers.
