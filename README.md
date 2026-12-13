
# CodeAtlas

A COBOL-first AI coding assistant for CODERED '26, Unisys PS-02.

Built by Beyond Binary.

## Prototype workflow

1. Load a COBOL program and its COPYBOOK.
2. Explore the code using source-grounded AI answers.
3. Follow evidence to the relevant source lines.
4. Request a code change in natural language.
5. Review the proposed edit and unified diff.
6. Reject or accept the proposal.
7. Re-parse the accepted candidate and inspect validation results.

## Repository layout

- `frontend/` — React web workbench
- `backend/` — FastAPI API, parser, retrieval and AI integration
- `sample-cobol/` — COBOL program and COPYBOOK fixtures
- `tests/` — automated backend tests
- `docs/` — API contracts, examples and project documentation

## Prerequisites

- Python 3.12
- Node.js and npm
- A Groq API key

## Environment setup

Create a local `.env` file in the repository root using `.env.example`.

Configure:

- `GROQ_API_KEY` — your Groq API key
- `GROQ_MODEL` — `openai/gpt-oss-120b`
- `BACKEND_PORT` — `8000`
- `CODEATLAS_ALLOWED_ORIGINS` — comma-separated frontend origins allowed to call the API (defaults to `http://localhost:5173`)
- `VITE_API_BASE_URL` — optional API base URL for a separately hosted frontend; leave unset when frontend and API share an origin

Never commit `.env` or expose API credentials.

## Backend setup

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

## Local parser index

CodeAtlas keeps a local SQLite index at `.codeatlas/index.sqlite3`. It indexes file hashes, parser symbols and spans, cross-references, and resolved or unresolved COPY/COPY REPLACING links. The index stores parser metadata only, not source text, and Git ignores the database. Set `CODEATLAS_INDEX_PATH` to use a different location.

The API dispatches source files through the parser registry. COBOL is the only bundled parser. The registry defines the Fortran adapter contract, but the project does not claim Fortran parsing support.

For a separate frontend/API deployment, set `VITE_API_BASE_URL` at frontend build time and set `CODEATLAS_ALLOWED_ORIGINS` on the API to the exact deployed frontend origin(s). Keep the Groq key on the backend only.

## Frontend setup

Open another terminal:

```bash
cd frontend
npm install
npm run dev
```

## Testing

From the repository root:

```bash
backend/.venv/bin/python -m unittest discover -s tests -v
```

For the frontend production build:

```bash
cd frontend
npm run build
```

## Scope and limitations

CodeAtlas supports a useful subset of COBOL syntax.

Unsupported syntax, unresolved COPYBOOK dependencies and unavailable compiler or test tools must be reported clearly.

Accepted edits currently update browser session state; they are not persisted to disk.

Fortran is an extension path, not a language implemented in this prototype.
