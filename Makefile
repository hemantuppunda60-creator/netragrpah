# NetraGraph Makefile
# Requires: docker compose v2, bash

COMPOSE        = docker compose
COMPOSE_PROD   = docker compose -f docker-compose.yml -f docker-compose.prod.yml
BACKEND_SVC    = backend
FRONTEND_SVC   = gateway

.PHONY: up down logs migrate test lint backup restore fixtures-dev shell-backend shell-frontend

## Start the full development stack (build first)
up:
	$(COMPOSE) up --build

## Stop all services
down:
	$(COMPOSE) down

## Tail all logs
logs:
	$(COMPOSE) logs -f

## Run Alembic migrations inside the backend container
migrate:
	$(COMPOSE) exec $(BACKEND_SVC) alembic upgrade head

## Run all tests (backend pytest + frontend vitest)
test: test-backend test-frontend

test-backend:
	$(COMPOSE) run --rm $(BACKEND_SVC) pytest tests/ -v

test-frontend:
	$(COMPOSE) run --rm --entrypoint "" $(FRONTEND_SVC) echo "frontend vitest runs in CI"
	cd frontend && npm run test -- --run

## Lint: ruff + black (backend) and eslint + prettier (frontend)
lint: lint-backend lint-frontend

lint-backend:
	$(COMPOSE) run --rm $(BACKEND_SVC) ruff check app tests
	$(COMPOSE) run --rm $(BACKEND_SVC) black --check app tests

lint-frontend:
	cd frontend && npm run lint

## Backup Postgres, Mongo and Neo4j to ./backups/
backup:
	bash deploy/scripts/backup.sh

## Restore from latest dump in ./backups/
restore:
	bash deploy/scripts/restore.sh

## Shell into the backend container
shell-backend:
	$(COMPOSE) exec $(BACKEND_SVC) bash

## Shell into the frontend build context (dev)
shell-frontend:
	cd frontend && bash
