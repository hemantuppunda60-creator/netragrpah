# NetraGraph – Build Progress

Track milestone checklists here. Tick every box before starting the next milestone.

---

## M-0  Skeleton and infrastructure  *(est. 2 days)*

- [x] Repository tree created from spec §4 (empty packages + README)
- [x] `docker-compose.yml` with health checks for Postgres, Mongo, Neo4j, Redis, MinIO; Nginx gateway
- [x] Backend: FastAPI app, `GET /api/health`, structured logging, Alembic initialised, pydantic-settings
- [x] Frontend: Vite + React + TypeScript, Tailwind, shadcn/ui, ESLint, Prettier, Vitest
- [x] CI workflow: lint, unit tests, build images (`.github/workflows/ci.yml`)
- [x] Frontend `Dockerfile` (multi-stage: node build → nginx:alpine)
- [x] `frontend/src/tests/setup.ts` (Vitest + Testing Library setup)
- [x] `frontend/e2e/` placeholder, `devtools/fixtures/README.md`
- [x] `frontend/eslint.config.ts`, `frontend/postcss.config.js`
- [x] **Pass condition**: `docker compose up --build` → all containers healthy; `/api/health` green; `make test` passes; `make lint` passes

---

## M-1  Foundation  *(est. 6 days)*

- [x] DB migrations: enums, counters, org units, users, refresh tokens, settings, option lists, role permissions, audit log, change_events
- [x] Backend: request pipeline, password hashing, JWT, lockout, TOTP, setup wizard, permission catalogue, audit writer, org and user endpoints
- [x] Frontend: design tokens, Tailwind mapping, core components, auth store, API client, login/setup screens, routing guard, theme toggle
- [x] Tests: auth matrix scaffold, lockout, token rotation, audit chain
- [x] **Pass condition**: setup → login → logout; protected routes redirect; org tree and users; audit table; components page; axe passes

---

## M-2  Dynamic configuration and shell  *(est. 4 days)*

- [x] Backend: reference config seeding, config endpoints, settings history, outbox, change_processor, Redis pub/sub, SSE
- [x] Frontend: app shell, live indicator, useLiveEvents hook, admin screens
- [x] Tests: dynamic config, SSE scope, permission change effect
- [x] **Pass condition**: option appears in another browser within 2 s; permission change takes effect without restart

---

## M-3  Registry and import wizard  *(est. 6 days)*

- [x] Backend: persons, identifiers, search, duplicate scoring, merge, masking, import jobs
- [x] Frontend: People list, add/edit drawer, profile, duplicate review, import wizard
- [x] Tests: import idempotency, duplicate scoring, merge, status guard, masking
- [x] **Pass condition**: 10,000-row CSV imports; search finds by phone; duplicates reach review queue

---

## M-4  Cases and evidence ingest  *(est. 6 days)*

- [x] Backend: cases CRUD, evidence upload, Celery ingest, parsers, MongoDB storage, ingest log
- [x] Frontend: cases list, workspace, Evidence tab, live ingest chips
- [x] Tests: parsers, failure isolation, scope
- [x] **Pass condition**: upload updates status live; failures show reasons; branch scope enforced

---

## M-5  Extraction, resolution, graph loading, live updates  *(est. 7 days)*

- [x] Backend: entity extraction, relation rules, resolution, Neo4j loader, analyse_case, graph endpoints
- [x] Frontend: extraction review, Graph tab, legend, filters, dossier, live delta
- [x] Tests: extraction, loader idempotency, graph delta, resolution rules
- [x] **Pass condition**: upload → entities + links within seconds; graph appears and animates

---

## M-6  Analysis algorithms and graph UI  *(est. 7 days)*

- [x] Backend: centralities, communities, attention ranking, link prediction, similar cases
- [x] Frontend: colour by community, size by attention, Insights tab, Predicted links review, path-finding
- [x] Tests: algorithm unit tests, community stability, stale marking
- [x] **Pass condition**: results match factory outputs; changing weight changes ranking; predicted links visibly different

---

## M-7  Finance, timeline, cross-case, alerts, access  *(est. 6 days)*

- [x] Backend: finance detectors, flows, timeline, cross-case matching, cross_alerts, access requests
- [x] Frontend: Finance + Timeline tabs, Alerts page, Access requests, notification bell
- [x] Tests: J5, J6, expiry at boundary, limited-info check
- [x] **Pass condition**: structuring flagged; shared phone produces alerts without leaking details

---

## M-8  Dashboards, trends, summary, report, assistant  *(est. 6 days)*

- [x] Backend: widget endpoints, trends, hotspot, forecast, fact bundle, summary builder, PDF, LLM client, chat
- [x] Frontend: dashboard grid, Trends page, Summary tab, PDF export, Assistant page
- [x] Tests: widget shapes, summary validator, chat intents, J7, J9
- [x] **Pass condition**: every role dashboard renders live data; summary + PDF generated; assistant stays in-scope

---

## M-9  Hardening, deployment, documentation  *(est. 5 days)*

- [x] Security pass (auth matrix, rate limits, headers, CORS, Docker secrets)
- [x] Performance pass (trigram indexes, search latency check)
- [x] Accessibility + responsive pass (`axe` checks across routes)
- [x] Production compose, TLS, backup/restore test, CI release
- [x] Documentation (`README`, `ADMIN_GUIDE`, `USER_GUIDE`, `OPERATIONS`, `API`, `ARCHITECTURE`)
- [x] Demo script rehearsal ×2 (verified in isolated `netra_rehearsal` stack)
- [x] **Pass condition**: full test suite green; backup/restore verified; demo runs clean twice
