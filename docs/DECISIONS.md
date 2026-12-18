# NetraGraph – Decision Log

Record every default choice taken here as the system is built.
Format: `[M-n] date – decision – reason`.

---

## M-0 Decisions

| Date | Decision | Reason / Spec reference |
| --- | --- | --- |
| 2026-11-28 | Use `cgr.dev/chainguard/minio:latest` with `mc ready local` healthcheck | `minio/minio` on Docker Hub and `quay.io/minio/minio` returned pull access denied / 401; Chainguard image provides S3-compatible MinIO anonymously |
| 2026-11-28 | Set Neo4j `heap_max_size=512m` and `pagecache_size=256m` in dev compose | Default Neo4j 5 pagecache + 1g heap exceeded the 1200m container memory limit on startup |
| 2026-11-28 | Used `python:3.12-slim` as backend base image with `tesseract-ocr` and `libmagic1` installed | Spec §5.3 says `python:3.12-slim, installs tesseract-ocr, libmagic` |
| 2026-11-28 | Used multi-stage Docker build for frontend: node:20 build stage → nginx:1.26-alpine serve stage | Spec §5.3 says "multi-stage: node build, then nginx" |
| 2026-11-28 | Postgres dev password set to `netra`/`netra` in docker-compose defaults | Spec §5.2 shows `postgresql+psycopg://netra:netra@postgres:5432/netragraph` as dev default |
| 2026-11-28 | `netra_net` bridge network used for all services | Spec §5.3: "All services on one network netra_net" |
| 2026-11-28 | Named volumes: `pg_data`, `mongo_data`, `neo4j_data`, `minio_data`, `redis_data` | Spec §5.3: "Named volumes: pg_data, mongo_data, neo4j_data, minio_data, redis_data. Nothing else is persisted." |
| 2026-11-28 | `restart: unless-stopped` on every service | Spec §5.3 explicit rule |
| 2026-11-28 | Backend entrypoint runs `alembic upgrade head` before Uvicorn | Spec §5.3: "The backend container, on start, runs alembic upgrade head, then ensures Neo4j constraints, MinIO buckets, and reference configuration rows, then starts Uvicorn." |
| 2026-11-28 | Health endpoint split into `/api/health/live` (liveness) and `/api/health` (readiness with dependency checks) | Spec §17 M-0: "GET /health … returns all services green"; docker compose healthcheck uses `/api/health/live` for speed |

---

## M-1 Decisions

| Date | Decision | Reason / Spec reference |
| --- | --- | --- |
| 2026-11-29 | Self-host Inter (`@fontsource-variable/inter`) and JetBrains Mono (`@fontsource/jetbrains-mono`), removing external Google Fonts links | Spec §13.2 requires offline-ready self-hosted fonts |
| 2026-11-29 | Use PostgreSQL `ENUM(..., create_type=False)` in SQLAlchemy ORM models for `role_code` and `org_level` | `psycopg` v3 strictly checks enum types and rejects `VARCHAR` binds on enum columns |
| 2026-11-29 | Cache generated dev `SETUP_TOKEN` in-process in `app.core.setup_state` when `SETUP_TOKEN` env var is unset | `get_settings()` is `@lru_cache(maxsize=1)` so mutating `os.environ` alone did not persist across calls |
| 2026-11-29 | Validate client IP with `ipaddress.ip_address` in `get_client_ip()` before writing to `INET` columns | Starlette `TestClient` sets `request.client.host = "testclient"`, which is invalid for PostgreSQL `INET` |
| 2026-11-29 | Add `axe-core` as frontend devDependency for automated accessibility testing of `/login` and `/setup` | Required by M-1 pass condition ("axe passes on login and setup") |

---

## M-2 Decisions

| Date | Decision | Reason / Spec reference |
| --- | --- | --- |
| 2026-11-29 | Cast `role_code[]` columns (`view_roles`, `edit_roles`) to `text[]` in raw SQL queries | `psycopg` v3 returns custom enum arrays as raw `"{}"` strings when queried via `text()`; casting to `text[]` yields native Python `list[str]` |
| 2026-11-29 | Run backend pytest suite against an isolated `netragraph_test` database recreated per session | Keeps tests deterministic and prevents polluting or colliding with the local development database |
| 2026-11-29 | Use `Response(status_code=204)` return type on FastAPI 204 endpoints | Prevents FastAPI/Pydantic assertion error (`Status code 204 must not have a response body`) under `from __future__ import annotations` |

---

## M-3 Decisions

| Date | Decision | Reason / Spec reference |
| --- | --- | --- |
| 2026-11-29 | Add `sharing_level` (`branch`, `district`, `state`) and `external_ref` (partial unique index) to `persons` in `0002_registry_and_imports` | Needed by §14.4 person drawer sharing selector and §15.4 idempotent re-uploads |
| 2026-11-29 | Execute `POST /api/imports/{id}/run` in 500-row streaming transactions with MinIO storage (and `/tmp` fallback in isolated tests) | Keeps memory constant and guarantees idempotency across re-uploads even when MinIO is mocked |

---

## M-4 Decisions

| Date | Decision | Reason / Spec reference |
| --- | --- | --- |
| 2026-12-01 | Use `csv.reader` on the first 15 lines for CSV header detection before `pandas.read_csv(..., chunksize=5000)` | Prevents `pandas` C-parser tokenization failures when bank/CDR CSVs include single-column preamble lines above the table header |
| 2026-12-01 | Two-pass column matching in `tabular.py` (exact synonym matches before fuzzy RapidFuzz matching) | Ensures exact `Debit`/`Credit` columns in single-account bank statements are not misclassified as `from_account`/`to_account` |
| 2026-12-01 | Store evidence bytes in MinIO `evidence` bucket with `/tmp/netragraph_uploads` fallback | Supports both production MinIO streaming and isolated test runs |

---

## M-5 Decisions

| Date | Decision | Reason / Spec reference |
| --- | --- | --- |
| 2026-12-01 | Load `spacy.load("en_core_web_sm")` with fallback to `spacy.blank("en")` + sentencizer + title-case/role-cue NER | Ensures entity extraction and sentence splitting work reliably in offline/slim builds where `en_core_web_sm` is not pre-downloaded |
| 2026-12-01 | Add `diff` JSONB column to `analysis_runs` in `0004_analysis_runs_and_graph` | Required by §14.6 Overview "What changed" panel and incremental live graph updates |

---

## M-6 Decisions

| Date | Decision | Reason / Spec reference |
| --- | --- | --- |
| 2026-12-02 | Use `python-louvain` (`community_louvain.best_partition(..., random_state=42)`) with Jaccard `>= 0.5` ID matching against the prior run's `INCLUDES.community` map | Guarantees deterministic, stable community IDs across re-runs per §11.4 |
| 2026-12-02 | Store `PREDICTED` edges in Neo4j alongside `link_predictions` PostgreSQL rows and mark all predicted edges `verified=False` | Ensures predicted links are always visually distinct (`"Predicted, unverified"`) and can be accepted/rejected transactionally per §11.6 |

---

## M-7 Decisions

| Date | Decision | Reason / Spec reference |
| --- | --- | --- |
| 2026-12-02 | Enforce access-grant expiry both on-read in `_has_active_grant` (`scoping.py`) and via hourly Celery Beat `expire_access_requests` task | Guarantees exact boundary expiry (`expires_at <= now()`) immediately on access and in background cleanup per §8.5 |
| 2026-12-02 | Run `detect_finance_patterns` and `detect_cross_case_matches` in `run_analyse_case` before the `enough_data` graph threshold check | Ensures small cases (e.g., 2-account transaction files or 1 shared phone) still produce financial flags and cross-branch alerts |

---

## M-8 Decisions

| Date | Decision | Reason / Spec reference |
| --- | --- | --- |
| 2026-12-03 | Store generated ReportLab PDFs in MinIO `reports` bucket with `/tmp/netragraph_reports` fallback and SHA-256 in `reports.params` | Matches M-3/M-4 storage pattern so PDF export and download work both in Docker MinIO and isolated integration tests |
| 2026-12-03 | Validate all LLM summary and chat outputs token-by-token against the cited canonical facts (`core/safety.py`) with 1 retry and automatic fallback to `template` | Guarantees zero hallucinated numbers/names or forbidden guilt words per §12.3–12.4 |

---

## M-9 Decisions

| Date | Decision | Reason / Spec reference |
| --- | --- | --- |
| 2026-12-08 | Implement `app/cli.py` using stdlib `argparse` instead of adding `typer` to `pyproject.toml` | Delivers every §18.5 operator command (`reset-admin-password`, `requeue-stuck`, `rebuild-graph`, `cleanup-demo`, `check-empty`) with zero extra container dependencies |
| 2026-12-08 | Support `*_FILE` Docker secrets, strict production CORS/secret validation, SlowAPI rate limiting, and conditional HSTS in `config.py` / `main.py` | Enforces §8 and §18.2 hardening without breaking development compose defaults |

---

## Extension Beyond Original Spec: Case Task Assignment

| Date | Decision | Reason / Scope |
| --- | --- | --- |
| 2026-12-18 | Add `case_tasks` table (`0007_case_tasks`), `task.create` / `task.update` / `task.approve` / `task.stats_view` permissions, and `To Do → In Progress → Testing → Completed` workflow | Enables Investigating Officers to assign case tasks to Analysts/Operators without silent privilege escalation (requires existing `can_view_case` / time-limited grant); Administrator sees aggregate status counts only |
