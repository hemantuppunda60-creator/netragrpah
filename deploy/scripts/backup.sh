#!/usr/bin/env bash
# backup.sh – dump Postgres, MongoDB and Neo4j data to ./backups/
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-./backups}"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
DIR="$BACKUP_DIR/$TIMESTAMP"
mkdir -p "$DIR"

echo "==> Backing up to $DIR"

# --- Postgres ---
echo "--> Postgres..."
docker compose exec -T postgres pg_dump -U netra netragraph | gzip > "$DIR/postgres.sql.gz"

# --- MongoDB ---
echo "--> MongoDB..."
docker compose exec -T mongo mongodump --db netragraph --archive | gzip > "$DIR/mongo.archive.gz"

# --- Neo4j (online backup via dump) ---
echo "--> Neo4j..."
docker compose exec -T neo4j neo4j-admin database dump neo4j --to-stdout | gzip > "$DIR/neo4j.dump.gz"

echo "==> Backup complete: $DIR"
