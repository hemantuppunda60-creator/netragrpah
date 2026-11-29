# NetraGraph – Operations Runbook

See spec §18 (10_deploy_decisions_appendix.md) for the full operations guide.
This file will be expanded in M-9.

## Quick reference

| Action | Command |
|---|---|
| Start | `docker compose up -d` |
| Stop | `docker compose down` |
| Logs | `docker compose logs -f [service]` |
| Migrate | `make migrate` |
| Backup | `make backup` |
| Restore | `make restore` |
| Health | `curl http://localhost:8080/api/health` |
