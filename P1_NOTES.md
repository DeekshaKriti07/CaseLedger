# Person 1: Vault and Ask the Case

## Run

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements-p1.txt
python -m pytest -q                                    # offline, uses stand-in models
echo "GEMINI_API_KEY=your-key" > .env
uvicorn dev.server:app --env-file .env                 # http://localhost:8000
python -m dev.eval_rag                                 # real models and real API
```

The first real run downloads the embedding and reranker models. Choose a demo user in the top bar.

Never commit `.env`, `storage/` or `*.db`. Add them to `.gitignore` before the first commit.

## Choosing a model provider

Set these in `.env`. Gemini is the default.

```
# Groq
LLM_PROVIDER=groq
GROQ_API_KEY=your-key

# Ollama (local, after: ollama pull qwen3:8b)
LLM_PROVIDER=ollama
```

`GROQ_MODEL` and `OLLAMA_MODEL` override the defaults.

## Optional settings

| Variable | Default |
|---|---|
| `GEMINI_MODEL` | `gemini-3.8-flash` |
| `RAG_MIN_SCORE` | `-4.0` (not yet calibrated) |

## What the team needs to provide

`dev/stubs/` stands in for teammate modules and is used only while the real one is missing.

| Module | Expected |
|---|---|
| `app/db.py` | `get_conn()` context manager with `sqlite3.Row`, commit on success; tables as in `dev/stubs/db.py` |
| `app/audit.py` | `log_event(action, user, evidence_id, details)`, `verify_chain() -> {"valid": bool}`, `details_json` stored as JSON |
| `app/integrity.py` | `integrity_gate(ids) -> (ok_ids, {blocked_id: reason})` |
| `app/contradict.py` | `extract_facts(evidence_id)` |
| `app/main.py` | include `vault.router` and `rag.router`; provide `templates/layout.html` with Tailwind, Alpine and a `content` block |

The demo user is read from a `user` cookie. Once the real `db.py` exists, update the fixture in `tests/conftest.py`.
Keep `chunks.id` as `AUTOINCREMENT` so ids are never reused.

## Not verified

- The real embedding and reranker models, and the real Gemini, Groq or Ollama services.
- Retrieval, citation and abstention targets.
- The pages in a browser.

## Limitations

- A verbatim quote does not prove that it supports the answer.
- Scanned PDFs are rejected. There is no OCR.
- The index and answer cache live in memory, so run a single worker.
- The dropdown user is not authentication.
- Fact extraction runs for statements only. Decide with Person 2 whether chat exports need it.

## Decisions to confirm

- A file that cannot be parsed is rejected. A file that parses but fails to index is kept and can be retried.
- `POST /api/evidence/{id}/reindex` and `GET /api/evidence/{id}/timeline` are new routes.
- `ask` returns an extra `error` field so an outage is not shown as "insufficient evidence".
