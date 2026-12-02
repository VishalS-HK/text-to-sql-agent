# Deploying

Three free-or-cheap services, set up in this order (each step needs the URL of the one before):

| Part | Where | Config in this repo |
|---|---|---|
| Postgres + Pagila | [Neon](https://neon.tech) | `deploy/neon-setup.sh` |
| API (FastAPI) | [Fly.io](https://fly.io), one machine + a 1 GB volume | `backend/fly.toml` |
| Web (Next.js) | [Vercel](https://vercel.com) | `frontend/` as is |

Secrets go into each service's dashboard or CLI, never into a committed file: the repo is public.

## 1. Neon: the database

1. Create a project (pick a region; Fly's should match it). Keep the default database, `neondb`.
2. **Connect** → copy the **direct** connection string (not "pooled"). It belongs to the owner role.
3. From the repo root (needs `psql` and `openssl`):

   ```bash
   NEON_OWNER_URL='postgresql://neondb_owner:...@ep-....neon.tech/neondb?sslmode=require' \
     ./deploy/neon-setup.sh
   ```

   It loads Pagila, creates the read-only `agent_ro` login with a random password, checks
   that it can read but not write, and prints the app's `DATABASE_URL`. Copy that for step 2.
   The owner string is needed only here; the app never gets it. Running the script again
   is safe: it skips the load and gives `agent_ro` a new password.

## 2. Fly.io: the API

```bash
brew install flyctl && fly auth login
cd backend
fly launch --no-deploy --copy-config   # creates the app; accept a new name if asked, then
                                       # put the same name and region in fly.toml
fly volumes create sessions --size 1   # skip if `fly volumes list` already shows one
fly secrets set ANTHROPIC_API_KEY='sk-ant-...' DATABASE_URL='<from step 1>'
fly deploy --ha=false                  # one machine: the volume and the rate limits need that
curl https://<app>.fly.dev/health      # {"status":"ok","database":true,...}
```

## 3. Vercel: the web app

1. **Add New → Project**, import the GitHub repo, set **Root Directory** to `frontend`.
2. Environment variable `NEXT_PUBLIC_API_URL` = `https://<app>.fly.dev` (no trailing
   slash). It is built into the page, so changing it later needs a redeploy.
3. Deploy, and note the site's address, e.g. `https://text2sql.vercel.app`.

## 4. Let the site call the API

In `backend/fly.toml`, set `CORS_ORIGINS` to the Vercel address, then `fly deploy` again:

```toml
CORS_ORIGINS = '["https://text2sql.vercel.app"]'
```

Vercel's preview deployments have other addresses, so the API refuses them; only the
production address works.

## 5. Check it

- Open the site, ask a question, ask a follow-up, edit and re-run the SQL.
- Rate limit, without spending on Claude (`/sql/run` makes no Claude call): the 31st
  run in a minute should be a 429.

  ```bash
  for i in $(seq 31); do curl -s -o /dev/null -w '%{http_code} ' -X POST \
    https://<app>.fly.dev/sql/run -H 'Content-Type: application/json' -d '{"sql":"SELECT 1"}'; done
  ```

- Logs: `fly logs` (JSON, one line per request and per answered question).

## Cost guards

- Per IP: 5 questions and 30 SQL runs a minute. For everyone: 200 questions a day.
  Change them with `CHAT_PER_MINUTE_PER_IP`, `SQL_RUNS_PER_MINUTE_PER_IP` and
  `DAILY_CHAT_CAP` under `[env]` in `fly.toml`.
- Also set a monthly spend limit in the Claude Console: the backstop if all else fails.
- The machine stops when idle, so the API costs little; the first request after a
  stop waits a few seconds while it starts. A stop also resets the rate-limit counts.
