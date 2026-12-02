# Text-to-SQL Agent

A conversational agent that turns plain-English questions into SQL, runs the SQL safely against a PostgreSQL database, and handles follow-up questions such as *"now only for 2023"* or *"break that down by month"*.

> 🚧 Work in progress. The build is split into small PRs; see the [roadmap](docs/PLAN.md).

## Stack
- **Backend:** Python 3.12, FastAPI, Claude (Anthropic SDK, tool use), SQLAlchemy, sqlglot
- **Database:** PostgreSQL 16 with the [Pagila](https://github.com/devrimgunduz/pagila) sample dataset
- **Frontend:** Next.js, shadcn/ui, Recharts
- **Deploy:** Docker, Neon, Render/Fly.io, Vercel

## Local development

Requires [uv](https://docs.astral.sh/uv/) and Docker.

```bash
cp .env.example .env          # then add your ANTHROPIC_API_KEY
./docker/fetch_pagila.sh      # download the Pagila sample data (pinned release)
docker compose up -d --wait   # start Postgres on localhost:5433 with Pagila loaded
cd backend
uv sync                 # install dependencies
uv run ruff check .     # lint
uv run pytest           # run tests
uv run fastapi dev app/main.py   # API on http://localhost:8000 (docs at /docs)
```

## Run the whole stack in Docker

Needs only Docker. The `app` profile adds the API and web app to the database:

```bash
cp .env.example .env          # then add your ANTHROPIC_API_KEY
./docker/fetch_pagila.sh      # download the Pagila sample data
docker compose --profile app up --build   # web on http://localhost:3000, API on :8000
```

Conversations are kept in the `sessions` volume; `docker compose down -v` deletes them
along with the database. Stop any local `fastapi dev` / `npm run dev` first: they use
the same ports.
