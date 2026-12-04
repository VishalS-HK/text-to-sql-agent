# Text-to-SQL Agent

[![CI](https://github.com/VishalS-HK/text-to-sql-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/VishalS-HK/text-to-sql-agent/actions/workflows/ci.yml)

Ask a database questions in plain English. The agent looks up the schema, writes the SQL, runs it safely on PostgreSQL, and handles follow-ups such as *"now only for store 2"* or *"break that down by month"*.

**[Try the live demo →](https://frontend-five-lake-3swzrtx9u6.vercel.app/)** The first question may take a few extra seconds while the API wakes up.

<!-- Demo video/GIF goes here -->

The data is [Pagila](https://github.com/devrimgunduz/pagila), a sample DVD rental store. Try this conversation:

1. *Which film categories bring in the most revenue?*
2. *Only count store 2.*
3. *Break that down by month.*

## Features

- **Follow-up questions:** each turn sees the whole conversation, including earlier SQL.
- **Live steps:** watch the agent inspect tables and run queries as it works.
- **Charts:** results become a line or bar chart when their shape fits.
- **Editable SQL:** see the query behind an answer, change it, and run it again.

## How it works

```mermaid
flowchart LR
    UI["Next.js chat"] -->|question| API["FastAPI"]
    API -->|live steps| UI
    API --> Agent["Agent loop"]
    Agent <-->|tool calls and results| Claude["Claude Haiku 5.5"]
    Agent --> Schema["list_tables<br/>describe_table"]
    Agent --> Guard["run_sql<br/>SQL guard"]
    Schema --> DB[("PostgreSQL<br/>read-only role")]
    Guard --> DB
    API <--> Sessions[("SQLite<br/>conversations")]
```

For a typical question, Claude:

1. calls `describe_table` for the tables it needs, so column names and joins are exact;
2. calls `run_sql`, and if the query fails, reads the error and fixes it;
3. answers in plain English, next to the SQL and the results.

The loop is written by hand on the Anthropic Messages API, with no agent framework. It is in [`agent.py`](backend/app/agent.py).

### Keeping the SQL safe

Model-written SQL passes through three layers:

| Layer | What it does |
|---|---|
| [SQL guard](backend/app/sql_guard.py) | Parses the query with sqlglot. Allows one read-only `SELECT`, blocks dangerous functions, and caps the rows. |
| [Transaction](backend/app/executor.py) | Runs the query read-only, with a 5-second timeout. |
| [Database role](docker/initdb/03-readonly-role.sql) | Connects as `agent_ro`, which is only granted read access. |

SQL edited by the user goes through the same checks.

## Evaluation

The agent answered **61 of 62 test cases correctly (98%)** in the latest run, using Claude Haiku 5.5. A case passes when the agent's query returns the same data as a reference query, however the SQL is written.

| Category | Passed |
|---|---|
| Simple | 8/8 |
| Join | 9/9 |
| Aggregate | 10/10 |
| Temporal | 6/6 |
| Complex | 15/15 |
| Edge cases | 5/5 |
| Follow-up | 5/6 |
| Ambiguous | 3/3 |

The one failure asked for two films and got five.

This is a test set written for this project, not a public benchmark. The 98% is a single run, and scores vary between runs. [Three earlier runs](backend/evals/runs) scored 92–95%; their failures led to a prompt fix, so the latest score is not from unseen questions. See the [full report](backend/evals/report.md).

## Run it locally

You need Docker and an [Anthropic API key](https://platform.claude.com).

```bash
git clone https://github.com/VishalS-HK/text-to-sql-agent.git
cd text-to-sql-agent
cp .env.example .env          # then add your ANTHROPIC_API_KEY
./docker/fetch_pagila.sh      # download the sample data
docker compose --profile app up --build
```

Open <http://localhost:3000>. The API docs are at <http://localhost:8000/docs>.

`docker compose down` stops everything. Adding `-v` also deletes the database and saved conversations.

<details>
<summary><b>Development setup</b></summary>

You also need [uv](https://docs.astral.sh/uv/) and Node 22. Create `.env` and download the sample data as above, and stop the full Docker stack first, because it uses the same ports.

```bash
# Database, from the repo root
docker compose up -d --wait

# API, on http://localhost:8000
cd backend
uv sync
uv run fastapi dev app/main.py

# Web app, on http://localhost:3000 (in a second terminal, from the repo root)
cd frontend
npm install
npm run dev
```

Run these from `backend/`:

```bash
uv run pytest                 # tests
uv run ruff check .           # lint
uv run python -m evals.run    # evals: calls Claude and overwrites evals/report.md
uv run python -m app.cli "top 5 customers by total payments"   # ask from the terminal
```

</details>

## Deployment

The demo runs on Vercel (web), Fly.io (API) and Neon (PostgreSQL). Per-visitor rate limits and a daily question cap keep API usage bounded. See the [deployment guide](docs/DEPLOY.md).

## Limitations

- The prompt is written for Pagila, so another database needs prompt changes and its own evals.
- Conversations and rate limits live on one API machine. Running several would need shared storage.
- Rate-limit counts reset when that machine restarts or goes idle.

## Built with

- **Backend:** Python 3.12, FastAPI, Anthropic SDK, SQLAlchemy, sqlglot
- **Frontend:** Next.js, TypeScript, Tailwind CSS, shadcn/ui, Recharts
- **Data:** PostgreSQL 16, SQLite
