# Changelog

All notable changes to NetraGraph are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added – M-0 Skeleton and infrastructure
- Repository tree created from spec §4.
- `docker-compose.yml` with all 10 services and health checks (Postgres, Mongo, Neo4j, MinIO, Redis, backend, worker, scheduler, change_processor, gateway).
- Backend: FastAPI skeleton with `GET /api/health/live` and `GET /api/health`; structured logging (structlog); Alembic initialised; pydantic-settings for all env vars.
- Frontend: Vite 5 + React 18 + TypeScript 5 skeleton; Tailwind CSS 3.4; shadcn/ui primitives; ESLint + Prettier; Vitest.
- CI workflow: lint → unit tests → build images.
- `Makefile` with `up`, `down`, `logs`, `migrate`, `test`, `lint`, `backup`, `restore`.
- `.env.example` with all variables from spec §5.2.
- Nginx dev and production configs.
- `docs/PROGRESS.md`, `docs/DECISIONS.md`, `docs/RUNBOOK.md`.
