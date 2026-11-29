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
