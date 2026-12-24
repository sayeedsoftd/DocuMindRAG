# Architecture — RAG from Scratch (AI Document Intelligence Platform)

This document defines the modular architecture separating the **React + Vite** frontend, the **FastAPI** backend, the **SQLite + SQLAlchemy + Alembic** persistence layer, and the upcoming **custom RAG pipeline** (built directly with **Sentence Transformers**, **FAISS**, and the **Google Gemini API** — no LangChain or LlamaIndex).

## High-Level System Diagram

```mermaid
flowchart LR
    subgraph Client["Frontend (React + Vite + Tailwind)"]
        UI["Pages & SaaS Layout"]
        Axios["Axios API Client"]
        UI --> Axios
    end

    subgraph API["Backend (FastAPI + Uvicorn)"]
        Main["app/main.py<br/>CORS + Error Handlers"]
        Routers["API v1 Routers<br/>health | auth | documents | chat | users"]
        Services["Domain Services Layer"]
        Main --> Routers
        Routers --> Services
    end

    subgraph RAG["Custom RAG Pipeline (Next Stages)"]
        Ingest["Ingestion & Chunking"]
        Embed["Sentence Transformers"]
        Vector["FAISS Vector Store"]
        LLM["Google Gemini API"]
        Ingest --> Embed --> Vector
        Vector --> LLM
    end

    subgraph Storage["Persistence"]
        DB["SQLite (WAL + FK)"]
        Files["Local File Store<br/>data/uploads"]
        Indexes["FAISS Index Files<br/>data/faiss_index"]
    end

    Axios -- "HTTP JSON (/api/v1)" --> Main
    Services --> RAG
    Services --> DB
    Ingest --> Files
    Vector --> Indexes
```

## Responsibility Boundaries

### Frontend (`frontend/`)
- **`src/api/`**: Centralized Axios instance with base URL from `VITE_API_BASE_URL`, request/response interceptors, and normalized error handling.
- **`src/context/`**: Theme state (`light` / `dark` / `system`) persisted to `localStorage` and applied via the root `dark` class.
- **`src/components/layout/`**: Reusable application shell (`AppLayout`, `AuthLayout`, `Sidebar`, `Navbar`).
- **`src/components/ui/`**: Primitive design-system components (`Button`, `Card`, `Input`, `Badge`, `ThemeToggle`, `EmptyState`, `PageHeader`, `StatusIndicator`).
- **`src/pages/`**: Route-level views (`Login`, `Register`, `Dashboard`, `Documents`, `AI Chat`, `Chat History`, `Settings`, `Profile`, `NotFound`).

### Backend (`backend/app/`)
- **`core/`**: Strongly-typed configuration via `pydantic-settings`, logging configuration, custom `AppException` hierarchy, and centralized FastAPI exception handlers returning a consistent JSON error envelope.
- **`db/`**: SQLAlchemy 2.0 `DeclarativeBase` and timestamp/UUID mixins, SQLite engine configured with `WAL` journal mode and `PRAGMA foreign_keys=ON`, `get_db` dependency, and automatic DB initialization helper.
- **`models/`**: Relational ORM models (`User`, `Document`, `DocumentChunk`, `Conversation`, `ChatMessage`) exported from `app/models/__init__.py` so Alembic autogenerate discovers all metadata.
- **`schemas/`**: Pydantic v2 request/response contracts cleanly decoupled from ORM models.
- **`api/v1/`**: Versioned, modular FastAPI routers mounted under `/api/v1`.
  - `health`: **Implemented** — live API status, environment info, SQLite connectivity check (`SELECT 1`), and schema readiness check.
  - `auth`, `documents`, `chat`, `users`: **Scaffolded** — documented in OpenAPI (`/docs`) and return standardized `501 Not Implemented` responses until their respective stages are built.
- **`services/`**: Clean domain package boundaries reserved for the custom RAG engine:
  - `ingestion/`: File validation, text extraction (PDF/DOCX/TXT/MD), and configurable overlapping chunking.
  - `embeddings/`: Local `sentence-transformers` model loading and batched embedding generation.
  - `vector_store/`: Per-workspace / global FAISS index management, persistence, ID mapping to `document_chunks.faiss_vector_id`, and similarity search.
  - `llm/`: Direct Google Gemini API client, grounded prompt construction, citation assembly, and streaming support.

## Data Model

```mermaid
erDiagram
    USERS ||--o{ DOCUMENTS : owns
    USERS ||--o{ CONVERSATIONS : owns
    DOCUMENTS ||--o{ DOCUMENT_CHUNKS : splits_into
    CONVERSATIONS ||--o{ CHAT_MESSAGES : contains

    USERS {
        string id PK
        string email UK
        string full_name
        string password_hash
        string role
        boolean is_active
        boolean is_verified
        string preferred_theme
        datetime created_at
        datetime updated_at
    }

    DOCUMENTS {
        string id PK
        string user_id FK
        string filename
        string original_filename
        string file_path
        string mime_type
        int file_size_bytes
        string file_hash
        string status
        int page_count
        int chunk_count
        string embedding_model
        datetime created_at
        datetime updated_at
    }

    DOCUMENT_CHUNKS {
        string id PK
        string document_id FK
        int chunk_index
        text content
        int token_count
        int char_count
        int page_number
        int faiss_vector_id
        string embedding_model
        datetime created_at
    }

    CONVERSATIONS {
        string id PK
        string user_id FK
        string title
        text system_prompt
        string model_name
        text document_scope_json
        boolean is_archived
        datetime created_at
        datetime updated_at
    }

    CHAT_MESSAGES {
        string id PK
        string conversation_id FK
        string role
        text content
        text sources_json
        text token_usage_json
        int latency_ms
        string model_name
        datetime created_at
    }
```

## Error Envelope Contract

All API errors — validation failures, HTTP errors, domain exceptions, and unhandled exceptions — return a consistent payload:

```json
{
  "error": {
    "code": "NOT_IMPLEMENTED",
    "message": "Document upload endpoint will be implemented in the next stage.",
    "details": null
  }
}
```

## Environment Configuration

- Secrets (such as `GEMINI_API_KEY` and `SECRET_KEY`) are loaded strictly from environment variables / `.env` files and never hardcoded or committed.
- Frontend only receives public configuration prefixed with `VITE_`.

## Planned Development Stages

1. **Stage 1 (Current)**: Architecture, FastAPI + React + Tailwind + SQLite + Alembic foundation, UI shell, health checks, and connectivity verification.
2. **Stage 2**: Authentication (password hashing, JWT access/refresh tokens), user profile & settings persistence.
3. **Stage 3**: Custom document ingestion pipeline (PDF/TXT/MD parsing, deterministic chunking), Sentence Transformers embeddings, and FAISS vector indexing.
4. **Stage 4**: Google Gemini API integration, hybrid/semantic retrieval, citation-grounded AI chat, and conversation history management.
5. **Stage 5**: Evaluation metrics, streaming responses, tests, and deployment hardening.
