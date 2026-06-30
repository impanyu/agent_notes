# agent_notes

A multi-agent, permissioned knowledge graph. A single **graph layer** holds every
user's markdown documents and binary files in one network; a **per-user interactive
agent** (one per user, plus a shared one for anonymous visitors) acts as both the
user's assistant *and* the keeper of the docs that user owns; a **coding agent**
scaffolds new tools. A React frontend exposes a **raw** browser-like mode (including a
graph view) and an **AI** chat-with-a-URL-bar mode.

## Architecture (bottom up)

1. **Graph layer** (`backend/agent_notes/notes/`) — the foundation everything else
   sits on. `NoteStore` is the single security boundary and the single store: every
   public method takes a `UserContext` and refuses to read/write what the caller
   can't see. **Markdown doc text lives in SQLite** (the `docs.content` column);
   **binary files live on the filesystem** with their metadata in SQLite. There is
   one unified graph shared by all users — each viewer simply sees the subset they're
   permitted to. Permissions are `(target, subject, level)` with `subject ∈ {user,
   authenticated, public}` and `level ∈ {read, edit}`; owner is implicit edit. Edges
   are reconstructed from markdown links (`[anchor](doc:slug)`, `[anchor](file:42)`,
   `[[wikilink]]`) on every write. The layer also owns deterministic
   adaptive-topology maintenance (`maintain()`) and a permission-filtered
   `graph_view()` for navigation.
2. **Auth** (`backend/agent_notes/auth.py`) — bcrypt + JWT. Missing/invalid token
   → an anonymous `UserContext.public()` that can still browse public-readable
   docs.
3. **LLM provider** (`backend/agent_notes/llm/`) — pluggable. `MockProvider` is
   deterministic, runs the whole loop with no API key; `AnthropicProvider` uses
   the official `anthropic` SDK with prompt caching on the system prompt.
4. **Agents** (`backend/agent_notes/agents/`):
   - `InteractiveAgent` — **one per user** (the anonymous public user gets a shared
     instance). It is the user's assistant *and* the keeper of the docs/files that
     user owns: it searches/reads across the graph, creates and updates the user's
     own docs, cross-links related docs, sets permissions, talks to the coding agent,
     and composes the AI-mode page payload. Every note write in the system flows
     through one of these — there is **no** separate system-wide note-keeping agent.
     Holds per-user memory (rolling turns + facts).
   - `CoderAgent` — MVP stub that records tool specs to disk.
5. **Scheduler** (`backend/agent_notes/scheduler.py`) — FastAPI lifespan-managed
   asyncio loop that calls the graph layer's `NoteStore.maintain()` every
   `AGENT_NOTES_MAINTAIN_INTERVAL` seconds (deterministic system code, no LLM).
   `0` (default) disables it.
6. **API** (`backend/agent_notes/api/`) — `/api/auth/*`, `/api/raw/*` (incl.
   `/api/raw/graph`), `/api/ai/*`, `/api/docs`, `/api/files`, `/api/permissions`.
   Every route delegates permission checks to `NoteStore`.
7. **Frontend** (`frontend/`) — React + Vite. Landing → Raw mode (markdown
   navigation with backlinks + a toggle-able SVG **graph view** of the network) → AI
   mode (URL-bar input, dynamically composed blocks: markdown / tables / SVG plots /
   file & doc links).

## Run

### Backend
```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'
cp ../.env.example ../.env  # then edit the secret
uvicorn agent_notes.main:app --reload
```

Backend listens on `http://localhost:8000`. Health check: `GET /api/health`.

### Frontend
```bash
cd frontend
npm install
npm run dev
```

Vite serves `http://localhost:5173` and proxies `/api/*` to the backend.

### Switching the LLM provider

`.env`:
```
AGENT_NOTES_LLM_PROVIDER=mock         # or "anthropic"
ANTHROPIC_API_KEY=sk-...              # required if provider=anthropic
AGENT_NOTES_LLM_MODEL=claude-sonnet-4-6
```

`mock` is fully deterministic and runs the entire agent loop with no API key —
ideal for CI and local dev.

### Background maintenance
```
AGENT_NOTES_MAINTAIN_INTERVAL=300   # seconds; 0 disables
```

## Tests
```bash
cd backend
pytest -q
```

Covers: notes layer (permissions, link indexing, list filtering, file ACLs),
auth (hash + JWT), agents (mock-provider end-to-end), API (auth flow, doc CRUD,
permission grant, AI query).

## Permission model — quick reference

| subject_type    | who it matches                            |
|-----------------|-------------------------------------------|
| `user`          | the specific `subject_id`                 |
| `authenticated` | any logged-in user (subject_id ignored)   |
| `public`        | everyone, including anonymous             |

"Allow all to read" = `(public, _, read)`. "Open editing" = `(public, _, edit)`.
"Members-only" = `(authenticated, _, read)`. Owner always has edit.

## Where to look next

- `backend/agent_notes/notes/store.py` — the security boundary, the unified store
  (docs in SQLite, files on disk), `maintain()`, and `graph_view()`.
- `backend/agent_notes/agents/interactive.py` — the per-user agent and the tool
  defs it uses to read/search/write the graph on the user's behalf.
- `backend/agent_notes/llm/mock.py` — the deterministic mock provider; useful as
  a reference for what tool calls the system expects.
- `frontend/src/components/AiMode.jsx` — composed-page rendering for the AI mode;
  `frontend/src/components/GraphView.jsx` — the raw-mode graph view.

## Known MVP simplifications
- `web_search` and `coder.generate_tool` are stubs (interfaces are real).
- Plot rendering is hand-rolled SVG, supports `bar` / `line` block types.
- Full-text search is SQLite `LIKE` (no vector store yet).
- No SSE streaming on `/api/ai/query` (request/response only for this pass).
- No password reset / email verification.
