#!/usr/bin/env bash
# restore.sh – restore Postgres, MongoDB and Neo4j from ./backups/<timestamp> (or latest)
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-./backups}"
PG_USER="${POSTGRES_USER:-netra}"
PG_DB="${POSTGRES_DB:-netragraph}"
MONGO_DB="${MONGO_DB:-netragraph}"

if [ -n "${1:-}" ]; then
  TARGET="$BACKUP_DIR/$1"
else
  TARGET=$(ls -1d "$BACKUP_DIR"/*/ 2>/dev/null | sort | tail -n 1 || true)
fi

if [ -z "$TARGET" ] || [ ! -d "$TARGET" ]; then
  echo "ERROR: no backup directory found in $BACKUP_DIR" >&2
  exit 1
fi

echo "==> Restoring from $TARGET"

if [ -f "$TARGET/postgres.dump" ]; then
  echo "--> Postgres ($PG_DB)..."
  docker compose exec -T postgres pg_restore -U "$PG_USER" -d "$PG_DB" --clean --if-exists < "$TARGET/postgres.dump"
elif [ -f "$TARGET/postgres.sql.gz" ]; then
  echo "--> Postgres ($PG_DB legacy sql.gz)..."
  zcat "$TARGET/postgres.sql.gz" | docker compose exec -T postgres psql -U "$PG_USER" "$PG_DB"
fi

if [ -f "$TARGET/mongo.archive.gz" ]; then
  echo "--> MongoDB ($MONGO_DB)..."
  docker compose exec -T mongo mongorestore --db "$MONGO_DB" --archive --gzip --drop < "$TARGET/mongo.archive.gz"
fi

if [ -f "$TARGET/neo4j.dump.gz" ]; then
  echo "--> Neo4j..."
  docker compose stop neo4j
  zcat "$TARGET/neo4j.dump.gz" | docker compose run --rm neo4j neo4j-admin database load neo4j --from-stdin --overwrite-destination
  docker compose start neo4j
fi

if [ -d "$TARGET/minio" ]; then
  echo "--> MinIO buckets..."
  docker compose cp "$TARGET/minio/." minio:/tmp/minio_restore
  docker compose exec -T minio sh -c 'mc alias set local http://localhost:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null && mc mirror --overwrite /tmp/minio_restore local/ && rm -rf /tmp/minio_restore'
fi

echo "==> Restore complete."
