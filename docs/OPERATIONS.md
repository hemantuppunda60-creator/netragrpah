# NetraGraph Operations & Deployment Guide

## 1. Pre-Deployment Checklist
1. **Remove any synthetic demo data** before real deployment:
   ```bash
   docker compose exec backend python -m app.cli cleanup-demo --yes
   docker compose exec backend python -m app.cli check-empty
   ```
2. **Keep `.env` and keys out of git**: `.env`, `.env.*`, `*.pem`, `*.key`, `*.crt`, and `devtools/fixtures/generated/` are gitignored.
3. **Production secrets**: Use `APP_ENV=production`, a 64+ character `SECRET_KEY`, non-wildcard `CORS_ORIGINS`, and `ENABLE_DOCS=false` (or mount Docker secrets via `*_FILE` environment variables).

## 2. Production Startup
```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```
- Only Nginx (`gateway`) publishes ports `80` (redirects to HTTPS) and `443` (TLS).
- PostgreSQL, MongoDB, Neo4j, Redis, and MinIO sit on the internal Docker network with no host ports published.

## 3. Backups & Restore
- **Backup**: `bash deploy/scripts/backup.sh` (dumps PostgreSQL `-Fc`, MongoDB `--archive --gzip`, Neo4j dump if online, optionally encrypts with `age` via `BACKUP_AGE_RECIPIENT`, and writes `backups/status.json`).
- **Restore**: `bash deploy/scripts/restore.sh [YYYYMMDD_HHMMSS]` (restores PostgreSQL, MongoDB, and Neo4j).

## 4. Operator CLI (`python -m app.cli`)
All CLI mutations record an audit entry with actor `cli`:
- `reset-admin-password <officer_id>` — sets a temporary password and forces change on next login.
- `requeue-stuck --older-than 30` — marks timed-out `running` analysis runs as failed.
- `rebuild-graph [--case NGPS/2026/0001]` — re-queues graph/analysis rebuilds.
- `cleanup-demo [--yes]` — removes `DEMO_ANALYST`, `DEMO_IO`, `NGPS/2026/0003`, and their artifacts.
- `check-empty` — prints row counts and exits non-zero if demo data is present.

## 5. Health & Monitoring
- `GET /api/health` (liveness) & `GET /api/health/ready` (readiness across Postgres, Mongo, Neo4j, Redis, MinIO).
- Check `X-Request-ID` response headers to correlate user reports with structured JSON logs.
