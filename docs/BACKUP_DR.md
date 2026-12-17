# Backup & Disaster Recovery

How Empvanta HRMS data is backed up, and how to bring the service back after data loss or a hosting outage.

## Targets

| | Target | How |
|---|---|---|
| **RPO** (max data loss) | 24 h, or minutes with point-in-time recovery | nightly encrypted backup + managed Postgres PITR |
| **RTO** (time to restore) | 4 h | scripted restore + redeploy from git (runbook below) |
| Backup retention | 35 days local, 1 year off-site (monthly) | `RETAIN_DAYS`, off-site bucket lifecycle |
| Restore drill | quarterly | "Drill" section below, result logged in the ops register |

## What is backed up

| Data | Where it lives | Backup |
|---|---|---|
| All HR data (staff, attendance, leave, payroll, roster, audit log, alerts) | PostgreSQL | `pg_dump` custom format, in `ops/backup.sh` |
| Face templates | PostgreSQL schema `biometric`, already Fernet-encrypted | same dump (still encrypted inside) |
| Employee documents (PAN, Aadhaar, certificates) | `UPLOAD_DIR` (Render disk `/app/uploads`) | `uploads.tgz` in the same backup |
| Code, migrations, infra | GitHub `ravindericon/hrms` | git (no secrets in the repo) |
| **Secrets**: `BIOMETRIC_KEYS`, `JWT_SECRET`, backup passphrase | secrets vault / password manager, **never in a backup** | kept by two named admins |

> Without the same `BIOMETRIC_KEYS`, restored face templates cannot be decrypted and every employee must re-enrol.
> Store the keys in the company vault the day they are generated.

Each backup is one file, `hrms-<UTC timestamp>.tar.gpg`. It is AES-256 encrypted with the backup passphrase and holds
`db.dump`, `uploads.tgz`, `SHA256SUMS` and a `MANIFEST`. `backup.sh` checks that the dump is readable before it
encrypts it.

## Layers of protection

1. **Managed Postgres (Render).** Paid plans include daily snapshots and point-in-time recovery. The retention window
   depends on the plan, so check *Database → Recovery*. This is the fastest way to undo a bad change: restore to a new
   database just before the mistake.
2. **Render disk snapshots** cover `/app/uploads`. Check the snapshot schedule and retention in the disk settings.
3. **`ops/backup.sh` (nightly, off-site).** This copy does not depend on Render. It runs as a Render Cron Job or on any
   server that has `pg_dump` (same major version as the database), `gpg` and optionally `rclone`:
   ```bash
   DATABASE_URL=... UPLOAD_DIR=/app/uploads BACKUP_DIR=/backups \
   BACKUP_PASSPHRASE_FILE=/etc/secrets/backup_pass BACKUP_RCLONE_REMOTE=s3:empvanta-hrms-backups \
   ./ops/backup.sh
   ```
   Schedule: `30 20 * * *` (UTC), which is 02:00 IST, after the 01:00 IST automation jobs. Set the off-site bucket to
   *object lock / versioning*, so ransomware or a mistaken delete cannot remove backups.

## Restore runbook

Use this when data is lost or corrupted, or the hosting account or region is gone.

1. **Declare the incident.** Note the time and the last known-good time. If the cause is not understood yet, stop the
   API so the scheduler does not write more data: *Render → hrms-api → Suspend*.
2. **Pick the restore point.**
   - Bad change within the PITR window: Render *Recovery → restore to a new database* at the time just before it.
     Then skip to step 5.
   - Otherwise: the newest backup file from before the incident (off-site bucket).
3. **Create an empty database.** Use a new Render Postgres, or any Postgres of the **same or a newer major version**.
4. **Verify, then restore:**
   ```bash
   BACKUP_PASSPHRASE_FILE=/path/pass ./ops/restore.sh hrms-<stamp>.tar.gpg                 # checksums + manifest only
   BACKUP_PASSPHRASE_FILE=/path/pass ./ops/restore.sh hrms-<stamp>.tar.gpg \
       --db "$NEW_DATABASE_URL" --uploads /app/uploads --yes
   ```
5. **Point the API at it.** Set `DATABASE_URL` to the new database. `BIOMETRIC_KEYS` and `JWT_SECRET` must be the **same**
   as before. Deploy. On start the API runs `alembic upgrade head`, so a backup from an older release is migrated
   forward.
6. **New hosting (region or account lost).** Create the services from `render.yaml` (*New → Blueprint*) or any Docker
   host using `backend/Dockerfile`. Restore as above. Then update the dashboard's `/api/*` rewrite and the app's
   `API_BASE_URL` if the API address changed.
7. **Smoke checks:**
   - `GET /health` returns `{"status":"ok"}`.
   - An admin can log in on the dashboard. Staff count and the latest punches match the restore point.
   - A test employee can punch. This proves the face templates decrypt, so the keys are right.
   - An employee document opens (uploads restored). *Compliance & Automation* shows the jobs running.
8. **Resume.** Un-suspend services and tell users. Data entered after the restore point (punches queued offline in the
   app sync again on their own) must be re-entered from paper or the kiosk logs.
9. **Write it up.** Record the cause, data loss window and actions in the ops register.

## Drill (quarterly)

Restore last night's backup into a throw-away database, compare counts, and drop it:
```bash
createdb hrms_drill
BACKUP_PASSPHRASE_FILE=... ./ops/restore.sh <latest>.tar.gpg --db postgresql://.../hrms_drill --uploads /tmp/drill --yes
psql .../hrms_drill -c "select count(*) from staff; select max(captured_at_utc) from attendance_events;"
dropdb hrms_drill
```
Last drill: 2026-12-18 on the demo data. 35 tables; staff, attendance, payslips and alerts counts identical to the
source; schema version 0008.

## Security notes

- Backups are always encrypted (the script refuses to run without a passphrase file). The passphrase is held by two
  people and is not stored next to the backups.
- The dump contains personal data (names, phone numbers, masked Aadhaar, salary). Off-site storage must be in India
  and access-logged.
- Biometric templates stay Fernet-encrypted inside the dump. Purge rules (`biometric_retention_days_after_inactive`)
  apply to the live database. Backups age out within the retention window.
