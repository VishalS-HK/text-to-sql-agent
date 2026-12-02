// Where the backend lives. NEXT_PUBLIC_ variables are inlined into the browser bundle
// when `next build` runs, so a deployed build must be built with the real URL set.
// The default matches `uv run fastapi dev app/main.py` on this machine.
export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(
  /\/+$/,
  "", // drop a trailing slash so `${API_URL}/chat` never has two
);
