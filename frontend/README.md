# Frontend

Next.js (App Router, TypeScript) + Tailwind + shadcn/ui chat UI for the text-to-SQL agent.

```bash
npm install
cp .env.example .env.local   # optional: only if the API is not on http://localhost:8000
npm run dev                  # http://localhost:3000
```

The backend must be running (`cd ../backend && uv run fastapi dev app/main.py`) and must
allow this origin in `CORS_ORIGINS` (`http://localhost:3000` is the default). The badge
in the header shows whether the browser can reach the API and the database.

Checks (also run in CI): `npm run lint`, `npm run typecheck`, `npm run build`.

- `src/lib/api/types.ts`: TypeScript twins of the backend's response models.
- `src/lib/api/client.ts`: typed `getHealth`, `chat` and `getSession`; errors throw `ApiError`.
- `src/components/ui/`: shadcn/ui components (generated; add more with `npx shadcn add <name>`).
