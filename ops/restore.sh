#!/usr/bin/env bash
# Restore a backup made by ops/backup.sh into a database + uploads directory.
#
#   ./ops/restore.sh backups/hrms-20261218T013000Z.tar.gpg \
#       --db postgresql://user:pass@host:5432/hrms_restore --uploads /app/uploads [--yes]
#
# Restores into the target database (objects are dropped and recreated). Without --yes it only verifies the backup.
set -euo pipefail

FILE="${1:?usage: restore.sh <backup.tar.gpg> --db <url> --uploads <dir> [--yes]}"; shift
DB="" UPLOADS="" YES=0
while [ $# -gt 0 ]; do
  case "$1" in
    --db) DB="$2"; shift 2 ;;
    --uploads) UPLOADS="$2"; shift 2 ;;
    --yes) YES=1; shift ;;
    *) echo "unknown option $1"; exit 2 ;;
  esac
done
: "${BACKUP_PASSPHRASE_FILE:?BACKUP_PASSPHRASE_FILE is required}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

gpg --batch --quiet --decrypt --passphrase-file "$BACKUP_PASSPHRASE_FILE" "$FILE" | tar -C "$WORK" -xf -
( cd "$WORK" && sha256sum -c SHA256SUMS )
cat "$WORK/MANIFEST"
pg_restore --list "$WORK/db.dump" | grep -c "TABLE DATA" | xargs echo "[restore] tables in dump:"

if [ "$YES" -ne 1 ]; then
  echo "[restore] backup verified. Re-run with --yes to restore into ${DB:-<--db>} and ${UPLOADS:-<--uploads>}."
  exit 0
fi
: "${DB:?--db is required}" "${UPLOADS:?--uploads is required}"
echo "[restore] restoring database"
pg_restore --clean --if-exists --no-owner --no-privileges --dbname="${DB/postgresql+psycopg:/postgresql:}" "$WORK/db.dump"
echo "[restore] restoring uploads into $UPLOADS"
mkdir -p "$UPLOADS" && tar -C "$UPLOADS" -xzf "$WORK/uploads.tgz"
echo "[restore] done. Start the API with the SAME BIOMETRIC_KEYS and JWT_SECRET, then run the smoke checks in docs/BACKUP_DR.md."
