# NetraGraph – Criminal Network Intelligence Platform

A browser-based platform for police stations that share one central registry of people and cases. Officers upload case documents; the system extracts entities, builds a network graph, and runs analytics.

## Quick start

```bash
cp .env.example .env
# Edit .env — set SECRET_KEY, NEO4J_PASSWORD, MINIO_ACCESS_KEY, MINIO_SECRET_KEY
docker compose up --build
```

Open **http://localhost:8080**. The first-run wizard will appear; follow the on-screen steps to create the initial administrator.

## Commands

| Command | Action |
|---|---|
| `make up` | Build and start all services |
| `make down` | Stop all services |
| `make logs` | Tail all logs |
| `make migrate` | Run Alembic migrations |
| `make test` | Run backend (pytest) and frontend (vitest) tests |
| `make lint` | Run ruff + black (backend) and eslint + prettier (frontend) |
| `make backup` | Dump Postgres, MongoDB and Neo4j to `./backups/` |
| `make restore` | Restore from latest dump in `./backups/` |

## Requirements

- Docker Desktop ≥ 4.x (or Docker Engine + Compose v2)
- 16 GB RAM recommended (8 GB minimum)
- Ports 8080 open (gateway)

## First-run steps

1. `cp .env.example .env` and set all required secrets.
2. `docker compose up --build`
3. Open http://localhost:8080 — the setup wizard appears.
4. Enter the **setup token** printed in the backend log (`SETUP TOKEN: …`).
5. Fill in the organisation name and administrator credentials.
6. Log in; follow the dashboard checklist to create branches, users, and import records.

## Project structure

```
netragraph/
├── backend/          Python 3.12 / FastAPI / Celery
├── frontend/         React 18 / Vite 5 / TypeScript 5
├── deploy/           Nginx configs and scripts
├── docs/             Progress, decisions, guides
└── devtools/         Development-only fixtures (never in images)
```

## Documentation

- `docs/PROGRESS.md` — milestone checklist
- `docs/DECISIONS.md` — design decision log
- `docs/RUNBOOK.md` — operations guide
- `/api/docs` — OpenAPI (enabled in development; set `ENABLE_DOCS=true` in production)
