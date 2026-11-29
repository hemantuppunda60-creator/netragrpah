#!/usr/bin/env bash
# restore.sh – restore from latest dump in ./backups/
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-./backups}"
LATEST=$(ls -1d "$BACKUP_DIR"/*/  2>/dev/null | sort | tail -n 1)

if [ -z "$LATEST" ]; then
    echo "ERROR: no backup found in $BACKUP_DIR" >&2
    exit 1
fi

echo "==> Restoring from $LATEST"

# --- Postgres ---
echo "--> Postgres..."
zcat "$LATEST/postgres.sql.gz" | docker compose exec -T postgres psql -U netra netragraph

# --- MongoDB ---
echo "--> MongoDB..."
zcat "$LATEST/mongo.archive.gz" | docker compose exec -T mongo mongorestore --db netragraph --archive --drop

# --- Neo4j ---
echo "--> Neo4j (stop neo4j service first)..."
docker compose stop neo4j
zcat "$LATEST/neo4j.dump.gz" | docker compose run --rm neo4j neo4j-admin database load neo4j --from-stdin --overwrite-destination
docker compose start neo4j

echo "==> Restore complete."
