# NetraGraph

> **Disclaimer**: This is a demonstration project. All data in it is synthetic, and it must not be used with real criminal records without a security review and legal clearance.

On-premise Criminal Network Intelligence Platform built with FastAPI, React/TypeScript, PostgreSQL, MongoDB, Neo4j, MinIO, Redis, and Celery.

## Quick Start (Development / Evaluation)
1. Copy `.env.example` to `.env` and populate strong secrets (`SECRET_KEY`, `NEO4J_PASSWORD`, `MINIO_ACCESS_KEY`, `MINIO_SECRET_KEY`). **Never commit `.env`.**
2. Start the stack:
   ```bash
   docker compose up -d --build
   ```
3. Check the backend logs for the one-time `SETUP TOKEN`, then open `http://localhost:8080/setup` to complete first-run setup.

## Pre-Deployment Demo Cleanup
If synthetic demo data (`DEMO_ANALYST`, `DEMO_IO`, `NGPS/2026/0003`) was loaded for evaluation, remove it before real deployment:
```bash
docker compose exec backend python -m app.cli cleanup-demo --yes
docker compose exec backend python -m app.cli check-empty
```

## Documentation
- [Administrator Guide](docs/ADMIN_GUIDE.md)
- [User Guide (By Role)](docs/USER_GUIDE.md)
- [Operations & Deployment Guide](docs/OPERATIONS.md)
- [Architecture](docs/ARCHITECTURE.md)
- [API Reference (Generated from OpenAPI)](docs/API.md)
- [Build Progress](docs/PROGRESS.md) | [Decision Log](docs/DECISIONS.md) | [Changelog](CHANGELOG.md)
