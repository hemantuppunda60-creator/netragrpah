#!/usr/bin/env bash
# backup.sh – dump Postgres, MongoDB and Neo4j data to ./backups/ and write status.json
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-./backups}"
PG_USER="${POSTGRES_USER:-netra}"
PG_DB="${POSTGRES_DB:-netragraph}"
MONGO_DB="${MONGO_DB:-netragraph}"
TIMESTAMP=$(date -u +%Y%m%d_%H%M%S)
DIR="$BACKUP_DIR/$TIMESTAMP"
mkdir -p "$DIR"

echo "==> Backing up to $DIR"

echo "--> Postgres ($PG_DB)..."
docker compose exec -T postgres pg_dump -U "$PG_USER" -Fc "$PG_DB" > "$DIR/postgres.dump"

echo "--> MongoDB ($MONGO_DB)..."
docker compose exec -T mongo mongodump --db "$MONGO_DB" --archive --gzip > "$DIR/mongo.archive.gz"

echo "--> Neo4j..."
if docker compose exec -T neo4j neo4j-admin database dump neo4j --to-stdout | gzip > "$DIR/neo4j.dump.gz"; then
  echo "    Neo4j dump complete."
else
  echo "    Neo4j online dump skipped (graph can be rebuilt with: python -m app.cli rebuild-graph)."
  rm -f "$DIR/neo4j.dump.gz"
fi

echo "--> MinIO buckets (evidence, reports, imports)..."
mkdir -p "$DIR/minio"
docker compose exec -T minio sh -c 'rm -rf /tmp/minio_backup && mkdir -p /tmp/minio_backup && mc alias set local http://localhost:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null && mc mirror --overwrite local/ /tmp/minio_backup'
docker compose cp minio:/tmp/minio_backup/. "$DIR/minio/"
docker compose exec -T minio rm -rf /tmp/minio_backup

if [ -n "${BACKUP_AGE_RECIPIENT:-}" ] && command -v age >/dev/null 2>&1; then
  echo "--> Encrypting backup archives with age..."
  for f in "$DIR"/*.dump "$DIR"/*.gz; do
    [ -e "$f" ] || continue
    age -r "$BACKUP_AGE_RECIPIENT" -o "${f}.age" "$f" && rm -f "$f"
  done
fi

cat > "$BACKUP_DIR/status.json" <<EOF
{"status":"ok","last_success_at":"$(date -u +%Y-%m-%dT%H:%M:%SZ)","backup_dir":"$DIR"}
EOF

echo "==> Backup complete: $DIR"
