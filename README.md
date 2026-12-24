# RAG from Scratch — AI Document Intelligence Platform

A production-ready, full-stack **Retrieval-Augmented Generation (RAG)** platform engineered from scratch **without LangChain or LlamaIndex**.

## Tech Stack

| Layer | Technology |
| --- | --- |
| Frontend | React 19, Vite 6, Tailwind CSS v4, React Router v7, Axios, Lucide React, Recharts, React Markdown |
| Backend | Python 3.14, FastAPI, Uvicorn, Pydantic v2 |
| Auth & Security | Argon2id (`argon2-cffi`), JWT (`PyJWT`), HttpOnly refresh cookies, server-side session revocation |
| Database | SQLite (WAL mode + FK enforcement), SQLAlchemy 2.0, Alembic |
| PDF Engine | PyMuPDF + custom paragraph/sentence-aware overlap chunker |
| Embeddings | Sentence Transformers (`sentence-transformers/all-MiniLM-L6-v2`, 384-d, L2-normalized) |
| Vector Search | Local FAISS (`IndexIDMap2(IndexFlatIP)` exact cosine similarity, isolated per user) |
| Hybrid Retrieval | Okapi BM25 + Reciprocal Rank Fusion (RRF), query rewriting, reranking, contextual retrieval |
| LLM | Official Google Gen AI Python SDK (`google-genai`, async w/ retry & timeout) |

See [ARCHITECTURE.md](./ARCHITECTURE.md) for diagrams and ER schemas.

---

## Local Execution

### 1. Backend (FastAPI + SQLite + FAISS + Sentence Transformers)

> **Python version:** Use **Python 3.14** (or 3.11–3.13) — `faiss-cpu` does not yet ship Python 3.15 wheels.

```powershell
cd backend
& "C:\Program Files\Python314\python.exe" -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env

# Generate a strong SECRET_KEY and set it in backend/.env:
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
# Add your own GEMINI_API_KEY in backend/.env for live Gemini answer generation.

# Apply database migrations
.\.venv\Scripts\alembic.exe upgrade head

# Start API server (tip: set HF_HUB_DISABLE_XET=1 on Windows if first model download stalls)
$env:HF_HUB_DISABLE_XET="1"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- Health Check: `http://127.0.0.1:8000/api/v1/health`
- Swagger OpenAPI Docs: `http://127.0.0.1:8000/docs`

### 2. Frontend (React + Vite)

```powershell
cd frontend
npm.cmd install
Copy-Item .env.example .env
npm.cmd run dev
```

- App URL: `http://127.0.0.1:5173` (uses relative `/api/v1` proxy for same-origin HttpOnly cookies)

---

## Automated Tests & RAG Evaluation

Run from `backend/`:

```powershell
.\.venv\Scripts\python.exe tests/test_auth_integration.py
.\.venv\Scripts\python.exe tests/test_pdf_ingestion.py
.\.venv\Scripts\python.exe tests/test_vector_store.py
.\.venv\Scripts\python.exe tests/test_rag_pipeline.py
.\.venv\Scripts\python.exe tests/test_chat_api.py
.\.venv\Scripts\python.exe tests/test_advanced_rag.py
.\.venv\Scripts\python.exe tests/test_rag_evaluation.py
```

Build frontend for production from `frontend/`:

```powershell
npm.cmd run build
```

---

## Production Deployment

1. Copy `backend/.env.production.example` → `backend/.env` and populate `SECRET_KEY`, `GEMINI_API_KEY`, and strict HTTPS `CORS_ORIGINS`.
2. Ensure `DEBUG=false`, `ENABLE_DOCS=false`, `COOKIE_SECURE=true`, and `AUTO_CREATE_TABLES=false`.
3. Run migrations before starting the server:
   ```bash
   alembic upgrade head
   uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
   ```
   > **Important:** Run **`--workers 1`** when using SQLite + local in-process FAISS indexes so write locks and in-memory index bundles stay strictly consistent.
4. Build the frontend (`npm run build`) and serve `frontend/dist/` via Nginx/Caddy/CDN with `/api/*` reverse-proxied to FastAPI over HTTPS (keeping cookies same-origin).

### Ephemeral Hosting Limitations (Critical)

SQLite (`backend/data/rag_platform.db`), uploaded PDFs (`backend/data/uploads/`), and FAISS indexes (`backend/data/faiss_index/`) are **local disk files**. On ephemeral PaaS platforms (free-tier Render/Heroku/Railway containers without attached volumes, or serverless functions):
- **All users, PDFs, and vectors are wiped on every restart or redeploy.**
- Multi-replica horizontal scaling will split state across container disks.

For production persistence, either deploy on a **VPS / VM / container with a mounted persistent volume** for `backend/data/`, or migrate SQLite → PostgreSQL (`pgvector`), uploads → S3/GCS, and indexes → a shared vector service.

---

## Backup & Recovery

Back up all three stateful directories together to keep SQLite and FAISS synchronized:

```powershell
# Safe SQLite online backup (run inside backend/)
.\.venv\Scripts\python.exe -c "import sqlite3; src=sqlite3.connect('data/rag_platform.db'); dst=sqlite3.connect('backup_rag.db'); src.backup(dst); dst.close(); src.close()"

# Archive PDFs and FAISS indexes alongside backup_rag.db
Compress-Archive -Path backup_rag.db, data/uploads, data/faiss_index -DestinationPath rag_backup.zip -Force
```

To restore, stop Uvicorn, extract `rag_backup.zip` back into `backend/data/` (placing `backup_rag.db` at `backend/data/rag_platform.db`), run `alembic upgrade head`, and restart Uvicorn.
