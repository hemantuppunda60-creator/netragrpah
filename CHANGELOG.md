# Changelog

All notable changes to NetraGraph are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added – Case Task Assignment (Extension Beyond Original Spec)
- Reversible Alembic migration `0007_case_tasks` and `CaseTask` ORM model (`case_tasks` table) with `To Do`, `In Progress`, `Testing`, and `Completed` workflow.
- Permission keys `task.create`, `task.update`, `task.approve`, and `task.stats_view` in `core/permissions.py`, seeded `role_permissions`, and the Administration **Permissions** matrix screen (no hard-coded role checks).
- Backend router `routers/tasks.py` (`GET/POST /api/cases/{case_ref}/tasks`, `PATCH /api/cases/{case_ref}/tasks/{task_id}`, `GET /api/tasks/my`, `GET /api/tasks/stats`) enforcing `can_view_case` on assignees, sending `task_assigned` / `task_testing` notifications, and writing `task.create`, `task.assign`, and `task.status_change` audit entries.
- Dashboard widgets `my_tasks` (with overdue indicator) and `task_status_counts` (aggregate counts only for administrators, zero case details).
- Frontend `TasksTab` inside `CaseWorkspacePage.tsx` and dashboard widget cards in `DashboardWidgetCard.tsx`.
- Backend and frontend tests (`backend/tests/test_case_tasks.py`, `frontend/src/tests/case_tasks.test.tsx`).

### Added – M-9 Hardening, deployment, documentation
- Pre-deployment demo cleanup (`app/core/demo_cleanup.py`) and operator CLI (`app/cli.py`: `cleanup-demo`, `check-empty`, `reset-admin-password`, `requeue-stuck`, `rebuild-graph`).
- Security hardening (`config.py`, `main.py`): Docker `*_FILE` secrets, production CORS & 64-char `SECRET_KEY` enforcement, SlowAPI rate limiting, security headers + conditional HSTS, `ENABLE_DOCS=false` support, `.gitignore` rules for `.env.*` and private keys/certs.
- Backup/restore enhancements (`deploy/scripts/backup.sh` with `status.json` & optional `age` encryption, `deploy/scripts/restore.sh`), `.github/workflows/e2e.yml`, `.github/workflows/release.yml`, and `docker-compose.rehearsal.yml`.
- Full documentation suite: `README.md`, `docs/ADMIN_GUIDE.md`, `docs/USER_GUIDE.md`, `docs/OPERATIONS.md`, `docs/ARCHITECTURE.md`, and `docs/API.md` (generated from FastAPI OpenAPI via `devtools/export_openapi.py`).
- Hardening, auth-matrix, performance, and accessibility tests (`backend/tests/test_m9_hardening.py`, `frontend/src/tests/m9.a11y_responsive.test.tsx`).

### Added – M-8 Dashboards, trends, summary, report, assistant
- Alembic migration `0006_reports_and_chat` and ORM models (`ChatSession`, `ChatMessage`, `Report`).
- Live dashboard widgets (`kpi_alerts`, `my_cases`, `recent_activity`, `attention_people`, `flagged_patterns`, `cases_by_status`, `crimes_over_time`) in `routers/dashboard.py`.
- Trends, 3-month moving-average + least-squares forecast, and grid hotspots API (`routers/hotspots.py`).
- Canonical fact bundle, safety validator (`core/safety.py`), optional OpenAI-compatible LLM client with pseudonymisation (`pipeline/llm.py`, `pipeline/prompts.py`), summary builder (`pipeline/summary.py`), ReportLab A4 PDF generator (`pipeline/pdf_report.py`), and `routers/reports.py`.
- Closed-intent investigative assistant (`pipeline/assistant.py`, `routers/chat.py`) with safety screening, 16-intent catalogue, and 20 msg/min rate limit.
- Frontend `SummaryTab`, `TrendsPage` (with `react-leaflet` map), `AssistantPage`, and M-8 dashboard widget cards.
- M-8 tests (`test_m8_dashboards_summary_chat.py`, `m8.dashboards_summary_chat.test.tsx`).

### Added – M-7 Finance, timeline, cross-case, alerts, access
- Alembic migration `0005_alerts_access_notifications` and ORM models (`CrossAlert`, `AccessRequest`, `Notification`).
- Financial pattern detectors (`app/pipeline/analytics/finance.py`) for `structuring`, `pass_through`, `fan_in`, `fan_out`, and `loop` using `finance.*` settings and SHA-1 fingerprints.
- Cross-case matching (`app/pipeline/analytics/cross_case.py`) creating bidirectional limited `cross_alerts` and `cross_alert` notifications without leaking restricted case details.
- Boundary-checked time-limited access grants (`core/scoping.py`) and scheduled `expire_access_requests` Celery Beat task.
- API endpoints: `GET /api/cases/{id}/graph/timeline`, `/finance/summary|transactions|trail`, `/api/alerts` + `/seen|/dismiss`, `/api/access-requests` + `/approve|/deny|/revoke`, and `/api/notifications` + `/read|/read-all`.
- Frontend `TimelineTab`, `FinanceTab`, `AccessTab`, `AlertsPage`, `AccessRequestsPage`, and live `NotificationBell`.
- M-7 tests (`test_m7_finance_alerts_access.py`, `m7.finance_alerts.test.tsx`) covering J5, J6, limited-info checks, boundary expiry, and revoke.

### Added – M-6 Analysis algorithms and graph UI
- Analysis pipeline (`app/pipeline/analytics/`): `subgraph.py` (case-scoped NetworkX projection with 20,000-node guard), `centrality.py` (weighted PageRank, weighted betweenness with `k=200` approximation > 2,000 nodes, degree), `communities.py` (Louvain `seed=42`, Jaccard `>= 0.5` stable ID matching, `new_community` & `bridge` flags), `ranking.py` (normalised attention score with plain-language reasons), `link_prediction.py` (Adamic-Adar + Jaccard for eligible pairs), and `similar.py` (case similarity with 10-min Redis caching).
- `run_analyse_case` task updates Neo4j `INCLUDES` & `PREDICTED` edges, upserts `AnalysisFlag` & `LinkPrediction`, computes run `diff`, increments `graph_version`, and emits `analysis.done`.
- `change_processor` (`mark_cases_stale_for_settings`) marks open cases `stale` on `graph.*`, `ranking.*`, or `finance.*` setting updates.
- Graph & Analytics API endpoints (`GET /api/cases/{id}/communities`, `/attention`, `/predictions`, `/flags`, `/similar`, plus `POST /api/predictions/{id}/accept|reject` and `POST /api/flags/{id}/acknowledge|dismiss`).
- Frontend `InsightsTab` (attention ranking, communities, `"Predicted, unverified"` links review, patterns/flags with `"How is this calculated?"` toggles), `GraphTab` enhancements (`Predicted` toggle, `Focus depth` 1–3, `Path to…` shortest path), Overview `"What changed"` card, and `ConfigPage` live attention weight total guard (`1.00`).
- M-6 graph factories (`tests/factories/graph_factories.py`), backend tests (`test_m6_analysis_and_insights.py`), and frontend tests (`m6.insights.test.tsx`).

### Added – M-3 Registry and import wizard
- Alembic migration `0002_registry_and_imports` and ORM models (`persons`, `identifiers`, `person_relations`, `duplicate_candidates`, `person_merges`, `import_jobs`).
- Canonical normalisation (`core/normalise.py`), org-unit scoping & §8.6 masking (`core/scoping.py`), and §11.2 duplicate scoring (`services/dedupe_service.py`).
- Backend routers: `persons` (trigram + identifier search, duplicate check, status guard, identifiers, relations, timeline), `duplicates` (queue, side-by-side detail, transactional merge with `person_merges` snapshot & audit, reject), and `imports` (5-step wizard, RapidFuzz column auto-mapping, 500-row streaming batch execution, saved templates, `errors.csv`).
- Live `kpi_registry` and `import_jobs` dashboard widgets and `registry.changed` / `import.done` SSE propagation.
- Frontend Registry & Import screens (`PeopleListPage`, `PersonDrawer`, `PersonProfilePage`, `DuplicatesPage`, `ImportWizardPage`).
- M-3 tests: duplicate scoring unit tests, masking/status/merge tests, 10,000-row CSV import idempotency (`test_m3_registry_and_import.py`), and frontend Registry/Import tests (`m3.registry.test.tsx`).

### Added – M-2 Dynamic configuration and shell
- Idempotent reference configuration seeding (`core/seed.py`) run on startup for `system_settings`, `option_lists`, `extraction_rules`, `role_permissions`, and `dashboard_layouts`.
- Redis-cached runtime stores (`core/settings_store.py`, `core/option_store.py`) with cache invalidation.
- Transactional outbox (`core/events.py`), `change_processor` polling loop (`FOR UPDATE SKIP LOCKED`, retry backoff, Redis pub/sub), and SSE stream (`POST /api/stream/ticket`, `GET /api/stream?ticket=`) with per-user/role filtering.
- Config, Dashboard, and Audit API routers (`routers/config.py`, `routers/dashboard.py`, `routers/audit.py`), including SHA-256 hash chain verification (`/api/audit/verify`) and CSV export (`/api/audit/export`).
- Frontend `useLiveEvents` SSE hook, `usePublicConfig`, dynamic role-based `DashboardPage` with empty widget states, and administration screens (`UsersPage`, `OrgUnitsPage`, `ConfigPage`, `PermissionsPage`, `DashboardsLayoutPage`, `AuditLogPage`).
- M-2 backend (`test_m2_dynamic_config.py`, 70 total passing) and frontend (`m2.admin.test.tsx`, 6 total passing) tests.

### Added – M-1 Foundation
- Alembic migration `0001_initial` for extensions (`pg_trgm`), enums (`role_code`, `person_status`, `sharing_level`, `org_level`), `counters`, `org_units`, `users`, `refresh_tokens`, configuration tables (`role_permissions`, `system_settings`, `system_settings_history`, `option_lists`, `custom_field_defs`, `extraction_rules`, `dictionary_terms`, `dashboard_layouts`, `import_templates`), append-only `audit_log` with immutability triggers, and `change_events`.
- SQLAlchemy 2.x ORM models for all M-1 tables.
- Backend core: Argon2id password hashing, HS256 JWT access tokens, rotating opaque refresh tokens with reuse revocation, TOTP helpers, 36-key permission catalogue (`core/permissions.py`), `require_permission` dependency, `write_audit()` SHA-256 hash chain with advisory lock `7001`, and standard `AppError` handlers.
- Backend routers: `setup` (`/api/setup/status`, `/api/setup/complete`), `auth` (`/login`, `/mfa`, `/refresh`, `/logout`, `/me`, `/password`, `/totp/*`, `/preferences`), `org_units` (`/tree`, CRUD), and `users` (CRUD, reset-password, revoke-sessions, activate/deactivate).
- Frontend design tokens (`styles/tokens.css`, `tailwind.config.ts`) and self-hosted Inter + JetBrains Mono fonts.
- Frontend core UI and common components (`Button`, `Input`, `Textarea`, `Select`, `Combobox`, `DatePicker`, `Checkbox`, `Switch`, `RadioGroup`, `Badge`, `StatusBadge`, `RiskBadge`, `Card`, `Tabs`, `Dialog`, `Drawer`, `ConfirmDialog`, `Toaster`, `Banner`, `EmptyState`, `ErrorState`, `Skeleton`, `StatCard`, `Stepper`, `DataTable`, `FileDropzone`, `CitationChip`, `KeyValueList`, `Timeline`), layout shell (`AppShell`, `ThemeToggle`, `LiveIndicator`, `IdleGuard`, `CommandPalette`, `NotificationBell`), `/dev/components` showcase, `LoginPage`, `SetupWizard`, `ForbiddenPage`, `NotFoundPage`, `useAuthStore`, and `apiFetch` with silent refresh.
- Backend tests (`test_auth.py`, `test_audit.py`, `test_permissions.py` – 64 passing) and frontend Vitest + `axe-core` accessibility tests (`auth.a11y.test.tsx` – 3 passing).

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

## [0.4.0] - Milestone 4: Cases and evidence ingest

### Added
- Migration `0003_cases_and_evidence` and ORM models (`Case`, `CaseMember`, `CasePerson`, `CaseNote`, `Evidence`, `CallRecord`, `Transaction`, `LocationEvent`).
- Case scoping (`can_view_case`, `can_edit_case`, `visible_cases_query`) in `app/core/scoping.py` and cleaning helpers in `app/pipeline/cleaning.py`.
- File parsers (PDF with Tesseract OCR fallback, DOCX, TXT, JPG/PNG with OCR + EXIF GPS, CSV/XLSX/JSON chunked tabular parser) in `app/pipeline/parsers/`.
- Celery task `ingest_evidence` in `app/pipeline/tasks.py` with MongoDB `raw_documents` + `ingest_logs` (`app/db/mongo.py`), SHA-256 duplicate skipping, and live SSE events.
- Cases and Evidence REST endpoints (`/api/cases/*`, `/api/evidence/*`), `case_service.py`, case-bound `call_records`/`transactions` import support, and live `kpi_cases`/`recent_cases` dashboard widgets.
- Frontend `CasesListPage`, `CreateCasePage`, `CaseWorkspacePage` (Overview + Evidence tabs, FileDropzone, Paste Text dialog, EvidenceDrawer), and M-4 backend/frontend test suites.

## [0.5.0] - Milestone 5: Extraction, resolution, graph loading, live updates

### Added
- Migration `0004_analysis_runs_and_graph` and ORM models (`AnalysisRun`, `AnalysisFlag`, `LinkPrediction`).
- Entity & relation extraction (`app/pipeline/extract/`): active regex rules, dictionary alternations, spaCy NER/sentencizer with Person confidence adjustments, and R1–R8 + structured `call_records`/`transactions` edges.
- Entity resolution (`app/pipeline/resolve.py`), idempotent Neo4j graph loader & re-keying (`app/pipeline/graph_load.py`), Neo4j constraints (`app/neo/client.py`), and `analyse_case` skeleton (`app/pipeline/tasks.py`, `app/workers/change_processor.py`).
- Extraction review & graph endpoints (`/api/evidence/{id}/extraction`, `/api/evidence/{id}/entities/{entity_id}/correct`, `/api/cases/{id}/people/unresolved`, `/api/cases/{id}/people/resolve`, `/api/cases/{id}/graph*`, `/api/cases/{id}/analysis/*`).
- Frontend Cytoscape visual language (`lib/graph-style.ts`), `GraphTab` (toolbar, filters, legend, List fallback, Dossier drawer, edge popover), `CaseWorkspacePage` Extracted tab & Extraction review panel, and M-5 tests.
