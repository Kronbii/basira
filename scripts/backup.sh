#!/usr/bin/env bash
# Basira backup — tars the shared DATA_DIR (uploads, heatmaps, reports, and
# the SQLite db in dev) and, when the docker stack is running, a pg_dump of
# the PostgreSQL database. Keeps the newest 14 archives and deletes older
# ones. Designed for power-cut-prone deployments: run it from cron/anacron
# nightly and copy the archives off-site or to a USB disk.
#
#   BACKUP_DIR (default <repo>/backups) — where archives are written
#   DATA_DIR   (default <repo>/data)    — what gets backed up
#
# Note: the tar is crash-consistent, not transactional. Schedule it at a
# quiet hour; a write that lands mid-archive is tolerated (tar exit code 1).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

# Shell-provided env wins over .env (compose semantics).
_sh_data_dir="${DATA_DIR:-}"
_sh_backup_dir="${BACKUP_DIR:-}"
if [[ -f "$ROOT/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT/.env"
  set +a
fi

DATA_DIR="${_sh_data_dir:-${DATA_DIR:-$ROOT/data}}"
BACKUP_DIR="${_sh_backup_dir:-${BACKUP_DIR:-$ROOT/backups}}"
KEEP=14
STAMP="$(date +%Y%m%d-%H%M%S)"
ARCHIVE="$BACKUP_DIR/basira-backup-$STAMP.tar.gz"

if [[ ! -d "$DATA_DIR" ]]; then
  echo "error: DATA_DIR '$DATA_DIR' does not exist — nothing to back up" >&2
  exit 1
fi

mkdir -p "$BACKUP_DIR"
STAGING="$(mktemp -d)"
trap 'rm -rf "$STAGING"' EXIT

# When the docker stack is up, also capture a consistent PostgreSQL dump.
if command -v docker >/dev/null 2>&1 \
   && [[ -n "$(docker compose ps -q postgres 2>/dev/null || true)" ]]; then
  echo "postgres container detected — running pg_dump..."
  docker compose exec -T postgres pg_dump -U basira -d basira \
    > "$STAGING/basira-postgres-$STAMP.sql"
  echo "pg_dump written ($(du -h "$STAGING/basira-postgres-$STAMP.sql" | cut -f1))"
else
  echo "no running postgres container — backing up DATA_DIR only (dev/SQLite mode)"
fi

echo "archiving $DATA_DIR -> $ARCHIVE"
# GNU tar exits 1 (not fatal) if a file changed while being read — accept it.
set +e
tar czf "$ARCHIVE" \
  -C "$(dirname "$DATA_DIR")" "$(basename "$DATA_DIR")" \
  -C "$STAGING" .
rc=$?
set -e
if [[ $rc -ne 0 && $rc -ne 1 ]]; then
  echo "error: tar failed with exit code $rc" >&2
  rm -f "$ARCHIVE"
  exit "$rc"
fi

echo "backup written: $ARCHIVE ($(du -h "$ARCHIVE" | cut -f1))"

# Retention: keep the newest $KEEP archives.
ls -1t "$BACKUP_DIR"/basira-backup-*.tar.gz 2>/dev/null \
  | tail -n +"$((KEEP + 1))" \
  | while IFS= read -r old; do
      echo "pruning old backup: $old"
      rm -f "$old"
    done

echo "done — $(ls -1 "$BACKUP_DIR"/basira-backup-*.tar.gz 2>/dev/null | wc -l) archive(s) in $BACKUP_DIR (keeping last $KEEP)"
