# NetraGraph Architecture

## 1. High-Level Topology
- **Gateway (`nginx`)**: Serves the React/Vite SPA, terminates TLS in production, proxies `/api/*` and SSE `/api/stream` (buffering disabled).
- **Backend (`FastAPI`, Python 3.12)**: Stateless REST + SSE API, JWT + Argon2id auth, RBAC + branch/district/state scoping, SlowAPI rate limiting, security headers.
- **Workers (`Celery` + `change_processor`)**:
  - `worker`: Evidence parsing (PDF/OCR, DOCX, XLSX, CSV, EXIF images), entity extraction, graph loading, NetworkX analysis, finance detectors, cross-branch matching.
  - `change_processor`: Polls PostgreSQL `change_events` outbox and publishes live SSE envelopes to Redis pub/sub (`netragraph:live`).
  - `scheduler`: Celery Beat for periodic expiry of time-limited access grants and scheduled maintenance.

## 2. Polyglot Data Stores
- **PostgreSQL 16**: Source of truth for org units, users, RBAC permissions, settings, cases, evidence metadata, registry persons/identifiers (`pg_trgm` trigram search), financial transactions, call records, cross-alerts, access requests, reports, chat sessions/messages, `change_events` outbox, and tamper-evident `audit_log` (SHA-256 hash chain + append-only trigger).
- **MongoDB**: Parsed document text, page/row provenance, and extracted chunks (`evidence_parsed`).
- **Neo4j**: Derived case entity graph (`Case`, `Person`, `Phone`, `Vehicle`, `BankAccount`, `Email`, `Location`, `Organization`, `INCLUDES`, `LINK`, `PREDICTED`). Rebuildable from PostgreSQL + MongoDB.
- **MinIO**: S3-compatible object storage for raw evidence (`evidence`), generated PDF reports (`reports`), and CSV/XLSX imports (`imports`).
- **Redis**: Celery broker/backend, SSE single-use tickets, and live pub/sub channel.

## 3. AI & LLM Safety Design
- Optional local OpenAI-compatible LLM (`LLM_BASE_URL`); system works fully with `llm.enabled = false`.
- **Pseudonymisation**: Person names, phone numbers, and bank accounts are masked before any outbound prompt and restored afterward.
- **Post-generation validator**: Drops statements citing unknown `fact_ids`, hallucinated numbers, or forbidden words (e.g. `guilty`, `innocent`), falling back to deterministic templates.
- **Assistant**: Intent-router only (never generates or executes SQL/Cypher).
