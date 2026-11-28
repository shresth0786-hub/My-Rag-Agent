<div align="center">

# 🚀 My-RAG-Agent
### Chat with Your Documents — Grounded, Cited, Production-Ready

> **Fork Notice:** This is a fork of [rounakkumarsah/Production-RAG-Agent](https://github.com/rounakkumarsah/Production-RAG-Agent) by **Rounak Kumar Sah**.
> Original work © 2026 Rounak Kumar Sah (MIT). Modifications © 2026 Shresth786. See `LICENSE`.

![Python](https://img.shields.io/badge/Python-3.12-blue?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-15-black?logo=next.js)
![TypeScript](https://img.shields.io/badge/TypeScript-5-3178C6?logo=typescript&logoColor=white)
![Tailwind](https://img.shields.io/badge/Tailwind-4-38bdf8?logo=tailwindcss&logoColor=white)
![Postgres](https://img.shields.io/badge/PostgreSQL-16-336791?logo=postgresql&logoColor=white)
![Qdrant](https://img.shields.io/badge/Qdrant-v1.12-red?logo=data&logoColor=white)
![Gemini](https://img.shields.io/badge/Gemini-3.8_Flash-orange?logo=google&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green)
![CI](https://github.com/shresth0786-hub/My-Rag-Agent/actions/workflows/ci.yml/badge.svg)

**Upload PDFs, DOCX, PPTX, XLSX, CSV, TXT, MD → Ask questions → Get streaming answers with sources.**

[✨ Features](#-what-it-does) • [🏗 Architecture](#-how-the-rag-system-works) • [📊 Performance](#-how-it-performs) • [📸 Screenshots](#-app-in-action) • [🚀 Run it](#-run-it-in-3-steps)

</div>

---

## ✨ What it does

| Capability | How |
|---|---|
| 📂 **Multi-format ingestion** | PDF (PyMuPDF) • DOCX • PPTX • XLSX • CSV • TXT • MD + OCR (PaddleOCR / Tesseract) |
| 🧠 **Adaptive chunking** | 500–2000 chars, 200 overlap, deterministic IDs, resume-safe |
| 🔍 **Grounded retrieval** | Qdrant cosine search, Top-K=5, min-score 0.63, max-gap 0.05 |
| 💬 **Streaming chat** | LangGraph + Gemini 3.8 Flash, markdown, code blocks, citations |
| 🛡️ **Resilient embeddings** | `gemini-embedding-001` 3072-dim, retries ×5, backoff 1s→16s + jitter |
| 📊 **Observability** | `/health` for API + Gemini + Postgres + Qdrant, doc/chunk counts |
| 🐳 **One-command deploy** | `docker compose up` → postgres + qdrant + backend |

---

## 🏗 How the RAG System Works

### 1. System Map

```mermaid
flowchart LR
    U[👤 User] --> F[Next.js 15 Frontend<br/>/dashboard /upload /documents /chat]
    F -->|/api/:path* proxy| B[FastAPI Backend :8000<br/>LangGraph RAG]
    B --> G[✨ Gemini 3.8 Flash<br/>Chat + Embeddings 3072d]
    B --> P[(PostgreSQL 16<br/>docs, chunks, conversations)]
    B --> Q[(Qdrant v1.12<br/>documents collection<br/>cosine vectors)]
    B --> H{Health Service}
    H --> G
    H --> P
    H --> Q
```

### 2. Ingestion Pipeline — from file to searchable vectors

```mermaid
flowchart TD
    A[📤 Upload<br/>max 50MB x10] --> V{Validate}
    V -->|ok| P[Parser by type<br/>PDF/DOCX/PPTX/XLSX/CSV/MD/Image]
    V -->|duplicate hash| D[⏭ Skip - already indexed]
    P --> C[✂️ Chunker<br/>500-2000 chars / 200 overlap<br/>deterministic ID]
    C --> E[🧬 Embed<br/>batch 5, retry x5<br/>backoff + jitter]
    E --> S[(Qdrant upsert +<br/>Postgres metadata)]
    S --> R[✅ Resume-safe<br/>recover stuck docs on boot]
```

### 3. Query Pipeline — from question to cited answer

```mermaid
sequenceDiagram
    participant U as User
    participant F as Next.js Chat
    participant B as FastAPI /query SSE
    participant Q as Qdrant
    participant G as Gemini 3.8 Flash
    U->>F: What is in my PDF?
    F->>B: POST /query + history (last 3 turns)
    B->>Q: embed query → top 5, score ≥0.63
    Q-->>B: 3-5 chunks + scores
    B->>G: LangGraph: context + history + prompt
    G-->>F: token stream
    F-->>U: markdown answer + [sources]
```

> No whole-document stuffing. Only the most relevant chunks go to the LLM — cheaper, faster, and grounded.

---

## 📊 How It Performs

This isn't a demo notebook — it's built for real documents and flaky networks.

### ⚙️ Live Configuration

| Stage | Setting | Value | Why it matters |
|---|---|---|---|
| Chunking | `MIN / MAX / OVERLAP` | 500 / 2000 / 200 | Keeps context coherent, avoids tiny or giant chunks |
| Embeddings | `EMBEDDING_BATCH_SIZE` | 5 | Safe for Gemini free-tier quotas |
| Embeddings | `MAX_EMBED_RETRIES` | 5, backoff 1s→16s + jitter | Survives rate limits |
| Retrieval | `RETRIEVAL_TOP_K` | 5 | Balanced recall vs prompt cost |
| Retrieval | `RETRIEVAL_MIN_SCORE` | 0.63 | Filters hallucinations |
| Retrieval | `RETRIEVAL_MAX_GAP` | 0.05 | Drops weak outliers |
| Chat | `MAX_HISTORY_PAIRS` | 3 | Keeps multi-turn context cheap |
| Upload | `MAX_UPLOAD_SIZE_MB` | 50, 10 files | Prevents OOM |

### 🧬 Resilience in Action

```
Upload 100-page PDF (free-tier Gemini)
  → Chunk 1-20  ✅  embedded
  → Chunk 21    ⚠️  429 rate-limit → wait 2s + jitter → retry ✅
  → Chunk 42    ⚠️  429 → auto shrink batch 5→2 → retry ✅
  → Crash?      🔄  on reboot: recover_stuck_documents() resumes
  → Re-upload same file? ⏭  hash match → skipped, 0 cost
```

### 📈 What to expect locally

| Operation | Typical | Where you see it |
|---|---|---|
| `docker compose up --build` | ~60-120s first build, ~10s after | `docker logs rag_backend -f` |
| Small doc (5 pages) indexing | 15-45s (free tier) | Dashboard → Documents → `indexing → ready` |
| Large doc (100+ pages) | 3-8 min (quota throttling, auto-retry) | Same + backend logs show backoff |
| Chat first token | 1-3s | Chat UI streams, sources appear at end |
| Health | <200ms | `GET /health` → `{gemini, postgres, qdrant: ok}` |

### 🩺 Health Visual

```mermaid
flowchart TB
    H[/GET /health/] --> A[API ok]
    H --> G[Gemini reachable?]
    H --> P[Postgres ping?]
    H --> Q[Qdrant collection documents exists?]
    A & G & P & Q --> O{all ok?}
    O -->|yes| OK[🟢 status: ok]
    O -->|no| DE[🔴 status: degraded + per-service detail]
```

Check it live: `http://localhost:8000/docs` → try `/health`, `/documents`, `/query`.

---

## 📸 App in Action

### 📊 Dashboard — system at a glance
Backend • Gemini • Postgres • Qdrant status + doc / chunk counts + storage.

![Dashboard](./screenshots/dashboard.png)

### 📤 Upload — drag, drop, index
Validation, duplicate detection, chunk progress, OCR fallback for scanned PDFs.

![Upload](./screenshots/upload.png)

### 📁 Documents — manage your knowledge base
Metadata, chunk stats, delete, re-index detection.

![Documents](./screenshots/documents.png)

### 💬 Chat — grounded answers with sources
Streaming markdown, code blocks, copy button, citations to exact chunks.

![Chat](./screenshots/chat.png)

---

## 🚀 Run it in 3 Steps

**Prereqs:** Docker Desktop running, Node 22+, Gemini API key from [AI Studio](https://aistudio.google.com/).

```powershell
# 1. Clone this fork
git clone https://github.com/shresth0786-hub/My-Rag-Agent.git
cd My-Rag-Agent

# 2. Env
Copy-Item .env.example -Destination .env
Copy-Item backend\.env.example -Destination backend\.env
# → edit backend\.env: GOOGLE_API_KEY=..., POSTGRES_PASSWORD=...

# 3a. Backend (postgres + qdrant + api)
cd backend
docker compose up --build -d
docker logs rag_backend -f

# 3b. Frontend (new terminal)
cd ..
npm install
npm run dev
```

Open:

- Frontend → `http://localhost:3000`
- API → `http://localhost:8000`
- Swagger → `http://localhost:8000/docs`
- Qdrant → `http://localhost:6333/dashboard`

> Frontend `/api/*` is proxied to `BACKEND_URL` (see `next.config.ts`). No CORS hassle in dev.

---

## 📂 Project Structure

```
My-Rag-Agent/
├── app/                  # Next.js routes: dashboard, chat, documents, upload, settings
├── components/           # chat-interface, dashboard-content, documents-list...
├── lib/api/              # typed client: health, documents, collections, query, upload
├── backend/
│   ├── app/
│   │   ├── api/          # health, documents, document_management, collections, query
│   │   ├── services/     # chunker, embedding_service, retrieval_service, rag_graph...
│   │   │   ├── embeddings/ # gemini provider + factory
│   │   │   ├── parsers/    # pdf, docx, pptx, xlsx, csv, image, md, txt
│   │   │   └── ocr/        # paddle + tesseract
│   │   ├── db/           # postgres + qdrant clients
│   │   └── main.py       # lifespan: create tables, ensure collection, recover stuck
│   ├── alembic/          # migrations
│   ├── Dockerfile        # builder → runtime, non-root appuser, uvicorn :8000
│   └── docker-compose.yml # postgres:16 + qdrant:v1.12.4 + backend
├── screenshots/
└── README.md
```

---

## 🔥 Why this is production-grade

- ✅ Deterministic chunk IDs — same file = same IDs, no duplicates
- ✅ Duplicate hash check before expensive embedding
- ✅ Resume interrupted indexing on boot
- ✅ Adaptive batch + exponential backoff + jitter
- ✅ Similarity threshold + score-gap filtering
- ✅ Streaming SSE, not blocking POST
- ✅ Request-ID + latency headers on every API call
- ✅ Non-root Docker, healthchecks, `depends_on: healthy`

---

## 📈 Roadmap — all shipped ✅

- [x] Background workers + async upload queue (`POST /upload?background=true` → `202` + `GET /jobs/{id}`, 2 in-process workers, requeue on boot)
- [x] Redis cache for hot queries (`REDIS_URL`, `QUERY_CACHE_TTL_SECONDS`, `X-Cache: HIT/MISS`, in-memory fallback)
- [x] Auth + multi-tenant collections (`POST /auth/register|login`, `GET /auth/me`, `AUTH_ENABLED=false` by default, per-user job scoping)
- [x] RBAC + observability dashboard (`admin/user/viewer` roles, `GET /stats` dashboard panel, `GET /metrics` Prometheus)
- [x] K8s manifests (`k8s/`), CI (`/.github/workflows/ci.yml`), eval suite (`backend/eval/eval_retrieval.py`)

Enable auth: set `AUTH_ENABLED=true` + `JWT_SECRET` in `backend/.env`, register via `POST /auth/register` (first user → admin).

> ✅ **Verified 2026-11-28:** CI passes on `main` (backend tests + frontend build + backend Docker build).
> `docker compose up -d --build` tested locally — backend `/health` reports `ok`
> (gemini + postgres + qdrant connected), async upload → job → indexed verified end-to-end.

---

## 📄 License

MIT — see `LICENSE`.

Original work © 2026 Rounak Kumar Sah. Fork modifications © 2026 Shresth786.

## 👨‍💻 Credits

**Original Author — Rounak Kumar Sah**
AI Automation Engineer | AI Agent Developer | GenAI Engineer
Original: https://github.com/rounakkumarsah/Production-RAG-Agent

**Fork Maintainer — Shresth786**
Modifications and maintenance of this fork.

<div align="center">

⭐ If this helped you, star it — it helps others find a working RAG starter.

</div>
