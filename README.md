# PrivateDocs Agent

A fully offline, on-premise, role-based RAG assistant for answering questions from confidential company PDFs with citations.

## Problem statement

Confidential documents can require slow manual searching, while public AI services create privacy risks. PrivateDocs Agent keeps document processing and question answering on the local machine.

## Features

- RAG answers grounded in PDFs with inline citations
- Local Ollama models: `llama3.2:3b` and `nomic-embed-text`
- JWT authentication and retrieval-level role filtering
- SQLite audit trail
- Summarize and checklist agent tools
- Streamlit chat, document, upload, and audit UI
- Card-based resume sections and assistant quick starts; `frontend/ui_upgrade_preview.html` is a static design preview, not the live app
- Animated theme with reduced-motion support, loaded after the app's base stylesheet

## Architecture

```text
backend/   FastAPI application, RAG services, and ingestion/evaluation tools
frontend/  Streamlit UI, page styles, and static assets
tests/     Automated tests and API smoke test
```

```text
Upload -> Parser -> Chunking -> Embeddings -> ChromaDB
Query -> JWT auth -> Role filter -> Retriever -> Local LLM -> Answer + citations
                                           |-> Agent router (summarize, checklist)
Every request -> Audit log (SQLite)
```

## Tech stack

| Component | Technology |
|---|---|
| PDF parsing | PyMuPDF |
| Vector database | ChromaDB |
| Embeddings | Ollama `nomic-embed-text` |
| Answer generation | Ollama `llama3.2:3b` |
| Backend | FastAPI, JWT |
| Audit | SQLite |
| UI | Streamlit |

## Setup and run

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
ollama pull llama3.2:3b
ollama pull nomic-embed-text

python -m backend.ingest data/engineer engineer
python -m backend.ingest data/finance finance

uvicorn backend.main:app --port 8000
streamlit run frontend/app.py
```

Run the focused automated tests with:

```powershell
python -m unittest tests.test_auth
python -m unittest tests.test_project_assistant_ui
```

### Optional GitHub private repository access

Public GitHub profiles and repositories work without an OAuth application. To connect a
GitHub account and read repositories available through that account:

1. Create a GitHub OAuth App.
2. Enable **Device Flow** in the OAuth App settings.
3. Copy `.env.example` to `.env` and set `GITHUB_CLIENT_ID`.
4. Restart the FastAPI backend and Streamlit app.

Example `.env`:

```dotenv
GITHUB_CLIENT_ID=your_oauth_app_client_id
# Optional: add permissions only if your GitHub app is configured for them.
GITHUB_OAUTH_SCOPE=
```

Do not commit `.env`. The client ID is public, but keep OAuth app credentials and tokens private.
The app currently stores authorization tokens only in backend memory and clears them on
disconnect or backend restart.

## Demo users

| Username | Password | Role |
|---|---|---|
| admin | admin123 | admin |
| engineer | eng123 | engineer |
| finance | fin123 | finance |

Users can also create an account from the sign-in page. New accounts receive engineer access by default.

## Evaluation results

| Metric | Result |
|---|---|
| Retrieval hit rate (file) | 20/20 = 100% |
| Retrieval hit rate (page) | 8/20 = 40% |
| Out-of-scope answered "Not found" | 3/3 |
| Engineer cannot retrieve finance chunks | PASS |

The 20-question evaluation used: `OSHA3120.pdf`, `OSHA3132.pdf`, `OSHA3138.pdf`, `OSHA3918.pdf`, `CONFINED_SPACE_PERMIT.pdf`, and `eb46c6204e404f4a94b71013335eb801.pdf`.

## Security notes

- PDF and model processing runs locally.
- Role filters are applied during ChromaDB retrieval.
- Every login and application action can be written to the SQLite audit log.
- Hardcoded demo users and the default JWT secret are for demonstration only.

## Limitations and future work

- Scanned PDFs require OCR.
- Hybrid search and reranking could improve retrieval.
- Docker, vLLM, a real user database, and document-level ACLs are future enhancements.

Screenshots: add images to `screenshots/`.
