#!/usr/bin/env bash
# Nightly backup: PostgreSQL (custom-format dump) + uploaded employee documents, encrypted, with retention.
#
#   DATABASE_URL=postgresql://user:pass@host:5432/hrms  UPLOAD_DIR=/app/uploads \
#   BACKUP_DIR=/backups  BACKUP_PASSPHRASE_FILE=/run/secrets/backup_pass  RETAIN_DAYS=35 \
#   ./ops/backup.sh
#
# Optional off-site copy: set BACKUP_RCLONE_REMOTE (e.g. "s3:hrms-backups") and have rclone configured.
# The face templates live in the database (already Fernet-encrypted); the BIOMETRIC_KEYS needed to read them are
# NOT in the backup - keep them in the secrets vault (see docs/BACKUP_DR.md).
set -euo pipefail

: "${DATABASE_URL:?DATABASE_URL is required}"
: "${BACKUP_PASSPHRASE_FILE:?BACKUP_PASSPHRASE_FILE is required (backups are always encrypted)}"
UPLOAD_DIR="${UPLOAD_DIR:-./backend/uploads}"
BACKUP_DIR="${BACKUP_DIR:-./backups}"
RETAIN_DAYS="${RETAIN_DAYS:-35}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$BACKUP_DIR"
PGURL="${DATABASE_URL/postgresql+psycopg:/postgresql:}"

echo "[backup] dumping database"
pg_dump --format=custom --no-owner --no-privileges --dbname="$PGURL" --file="$WORK/db.dump"
pg_restore --list "$WORK/db.dump" > /dev/null   # fail now if the dump is unreadable

echo "[backup] archiving uploads from $UPLOAD_DIR"
if [ -d "$UPLOAD_DIR" ]; then tar -C "$UPLOAD_DIR" -czf "$WORK/uploads.tgz" .; else tar -czf "$WORK/uploads.tgz" -T /dev/null; fi

( cd "$WORK" && sha256sum db.dump uploads.tgz > SHA256SUMS && printf 'created=%s\nsource=%s\n' "$STAMP" "${PGURL##*@}" > MANIFEST )
OUT="$BACKUP_DIR/hrms-$STAMP.tar.gpg"
tar -C "$WORK" -cf - db.dump uploads.tgz SHA256SUMS MANIFEST \
  | gpg --batch --yes --symmetric --cipher-algo AES256 --passphrase-file "$BACKUP_PASSPHRASE_FILE" -o "$OUT"
echo "[backup] wrote $OUT ($(du -h "$OUT" | cut -f1))"

if [ -n "${BACKUP_RCLONE_REMOTE:-}" ]; then
  echo "[backup] copying off-site to $BACKUP_RCLONE_REMOTE"
  rclone copy "$OUT" "$BACKUP_RCLONE_REMOTE/"
fi

echo "[backup] removing local backups older than $RETAIN_DAYS days"
find "$BACKUP_DIR" -name 'hrms-*.tar.gpg' -mtime +"$RETAIN_DAYS" -delete
