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

- [ ] DB migrations: enums, counters, org units, users, refresh tokens, settings, option lists, role permissions, audit log, change_events
- [ ] Backend: request pipeline, password hashing, JWT, lockout, TOTP, setup wizard, permission catalogue, audit writer, org and user endpoints
- [ ] Frontend: design tokens, Tailwind mapping, core components, auth store, API client, login/setup screens, routing guard, theme toggle
- [ ] Tests: auth matrix scaffold, lockout, token rotation, audit chain
- [ ] **Pass condition**: setup → login → logout; protected routes redirect; org tree and users; audit table; components page; axe passes

---

## M-2  Dynamic configuration and shell  *(est. 4 days)*

- [ ] Backend: reference config seeding, config endpoints, settings history, outbox, change_processor, Redis pub/sub, SSE
- [ ] Frontend: app shell, live indicator, useLiveEvents hook, admin screens
- [ ] Tests: dynamic config, SSE scope, permission change effect
- [ ] **Pass condition**: option appears in another browser within 2 s; permission change takes effect without restart

---

## M-3  Registry and import wizard  *(est. 6 days)*

- [ ] Backend: persons, identifiers, search, duplicate scoring, merge, masking, import jobs
- [ ] Frontend: People list, add/edit drawer, profile, duplicate review, import wizard
- [ ] Tests: import idempotency, duplicate scoring, merge, status guard, masking
- [ ] **Pass condition**: 10,000-row CSV imports; search finds by phone; duplicates reach review queue

---

## M-4  Cases and evidence ingest  *(est. 6 days)*

- [ ] Backend: cases CRUD, evidence upload, Celery ingest, parsers, MongoDB storage, ingest log
- [ ] Frontend: cases list, workspace, Evidence tab, live ingest chips
- [ ] Tests: parsers, failure isolation, scope
- [ ] **Pass condition**: upload updates status live; failures show reasons; branch scope enforced

---

## M-5  Extraction, resolution, graph loading, live updates  *(est. 7 days)*

- [ ] Backend: entity extraction, relation rules, resolution, Neo4j loader, analyse_case, graph endpoints
- [ ] Frontend: extraction review, Graph tab, legend, filters, dossier, live delta
- [ ] Tests: extraction, loader idempotency, graph delta, resolution rules
- [ ] **Pass condition**: upload → entities + links within seconds; graph appears and animates

---

## M-6  Analysis algorithms and graph UI  *(est. 7 days)*

- [ ] Backend: centralities, communities, attention ranking, link prediction, similar cases
- [ ] Frontend: colour by community, size by attention, Insights tab, Predicted links review, path-finding
- [ ] Tests: algorithm unit tests, community stability, stale marking
- [ ] **Pass condition**: results match factory outputs; changing weight changes ranking; predicted links visibly different

---

## M-7  Finance, timeline, cross-case, alerts, access  *(est. 6 days)*

- [ ] Backend: finance detectors, flows, timeline, cross-case matching, cross_alerts, access requests
- [ ] Frontend: Finance + Timeline tabs, Alerts page, Access requests, notification bell
- [ ] Tests: J5, J6, expiry at boundary, limited-info check
- [ ] **Pass condition**: structuring flagged; shared phone produces alerts without leaking details

---

## M-8  Dashboards, trends, summary, report, assistant  *(est. 6 days)*

- [ ] Backend: widget endpoints, trends, hotspot, forecast, fact bundle, summary builder, PDF, LLM client, chat
- [ ] Frontend: dashboard grid, Trends page, Summary tab, PDF export, Assistant page
- [ ] Tests: widget shapes, summary validator, chat intents, J7, J9
- [ ] **Pass condition**: every role dashboard renders live data; summary + PDF generated; assistant stays in-scope

---

## M-9  Hardening, deployment, documentation  *(est. 5 days)*

- [ ] Security pass (auth matrix, rate limits, headers, CORS, dep scan)
- [ ] Performance pass (indexes, slow query fixes)
- [ ] Accessibility + responsive pass
- [ ] Production compose, TLS, backup/restore test, CI release
- [ ] Documentation (README, ADMIN_GUIDE, USER_GUIDE, OPERATIONS, API, ARCHITECTURE)
- [ ] Demo script rehearsal ×2
- [ ] **Pass condition**: J1–J9 green in CI; backup/restore verified; demo runs clean twice
