# HRMS — Phase 1 (Web Platform)

Face-recognition attendance & workforce management for CNG-station contract staff.
Demo script, logins and Q&A: [docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md).
Phase 1 = cloud backend + business engines + React admin dashboard. Phase 2 (kiosk/mobile apps) consumes the API
documented in [docs/phase2-api-contract.md](docs/phase2-api-contract.md).

| Part | Stack |
|---|---|
| `backend/` | FastAPI, SQLAlchemy 2, **PostgreSQL**, Alembic, Fernet-encrypted biometrics, openpyxl/reportlab exports |
| `frontend/` | **React** (Vite), react-router. Node 18+ required (20 recommended) |
| `_legacy/` | The earlier prototype scaffold, kept for reference only. Safe to delete |

## Run locally

```bash
# 1. database (once)  -> role/db names below are the defaults in backend/.env.example
psql -U postgres -c "CREATE ROLE hrms LOGIN PASSWORD 'hrms_dev_pw' CREATEDB"
psql -U postgres -c "CREATE DATABASE hrms OWNER hrms"
psql -U postgres -c "CREATE DATABASE hrms_test OWNER hrms"

# 2. backend
cd backend
pip install -r requirements.txt
cp .env.example .env              # set JWT_SECRET and BIOMETRIC_KEYS for anything beyond local dev
python -m alembic upgrade head
python -m uvicorn app.main:app --port 8000        # OpenAPI docs: http://localhost:8000/docs

# 3. dashboard
cd ../frontend && npm install && npm run dev      # http://localhost:5173 (proxies /api -> :8000)
```

`SEED_DEMO=true` (default) seeds 2 regions, 3 control rooms, 3 stations with geo-fences, an AMO mapped to two of them, vendors, 18 staff,
three sample staff fields and one login per role (password `Admin@123`):
`superadmin@ / admin@ / central@ / amo@ / controlroom@ / operator@ / vendor@ hrms.test`.
To rebuild the demo data from scratch: drop the `public` and `biometric` schemas of the `hrms` DB, then `alembic upgrade head` and start the API.
**Set `SEED_DEMO=false` in any real environment.** Default roles are always seeded if missing and are never overwritten.

### Tests
```bash
cd backend && python -m pytest        # 121 tests; uses the hrms_test DB and runs the real Alembic migrations
```

## Organisation hierarchy (mirrors the DPR system)
`Region → Control Room → Station`, with **one AMO mapped per station** (an AMO can hold many stations). Master data is editable in
*Configuration → Regions / Control rooms / Stations*; nothing is hardcoded.

| Role (default) | Scope level | Sees |
|---|---|---|
| Station Operator | `station` | the stations assigned to the user |
| Control Room | `control_room` | all stations of the control rooms assigned to the user |
| AMO | `amo` | the stations whose *AMO* is this user (change the mapping on the station; access follows immediately) |
| Region-level custom roles | `region` | all stations of the assigned regions |
| Vendor | `vendor` | only their own deployed staff, across stations |
| Central Admin / Admin / Super Admin | `global` | everything |

## Configurable staff fields
Core fields (employee code, name, contact, station, vendor) are fixed; everything else is configured in *Configuration → Staff fields*:
add a field (text / number / date / select / yes-no, required, order, show in list & station report), edit it, **archive** it (hidden, data kept)
or **delete** it (data erased). The fields appear automatically on the staff form, profile, bulk-upload template and CSV/Excel import
(columns named by the field key), with server-side validation. Every change is audit-logged (`staff_field_*`).

## How the spec's rules are enforced

| Rule | Where |
|---|---|
| Role → capability list, no hardcoded permissions (#2, #10) | `roles` table; `app/rbac.py` only holds the capability catalogue + *seed* defaults; `app/deps.py::require()` resolves per request. New roles/stations/regions are API/UI config |
| Station/region/vendor scope on every read & write (#1) | `Scope` (`rbac.py`) + `scoped_staff()`; out-of-scope records return 404, not 403 |
| Face = verification, not identity (#3) | `biometric.verify` is 1:1 against an existing KYC'd staff record; `identify` is a kiosk UX hint only |
| Server decides face + geo (#4, #7) | `attendance_service.ingest_event`: the client's score is stored (`client_face_match_score`) but ignored; server score + server fence check decide. Mobile punches without GPS, with poor accuracy, or at a station without a fence are rejected |
| Idempotent sync (#6) | unique `client_uuid`; duplicate → `200 {duplicate:true}`; race-safe (savepoint + unique violation); `/attendance/sync` batches |
| Nothing silently lost (#5) | rejected punches are stored with `status=rejected` + `reject_reason` |
| Audit requests always recorded (#8) | `audit_service`: trigger → notify (outbox) → respond / `timed_out` sweep; see offline policy below |
| Compliance actions logged (#9) | blacklist/whitelist/deactivate/template enroll+delete/role change/geo-fence/settings/bulk upload/… all write `audit_logs` with actor, reason, station |
| Biometric protection | Fernet (MultiFernet → key rotation) in a **separate `biometric` schema**, `PUBLIC` revoked; never returned by any endpoint; deletion needs `face.delete` + reason; retention purge job for inactive staff |
| Admin can't manage admins | `admin` and `super_admin` are `protected` roles → only holders of `roles.manage` can assign/edit them |
| Reports = query + template | `app/reports/definitions.py`: one `@report(...)` function returns columns/rows; JSON/Excel/PDF exporters are generic |

### Audit-attendance offline / non-response policy
* A response is judged on the **device capture time** vs `respond_by`, and the server bounds how late it may *arrive*
  (`audit_offline_grace_minutes`, default 120) so a tampered clock cannot buy unlimited time.
* The sweeper marks unanswered requests `timed_out` at the deadline (never null). A genuine offline response captured
  before the deadline and synced within the grace period **upgrades** that record to `verified` / `non_compliant`
  (flagged `responded_offline`, audit-logged). Anything later stays `timed_out`.
* Face is always re-verified server-side; the response itself is idempotent on `client_uuid`.

## Operational notes
* **Scheduler** (`app/scheduler.py`) runs in-process: audit sampling, time-out sweep, biometric retention. Run exactly one
  instance with `RUN_SCHEDULER=true`; others `false`.
* **Production checklist**: set `JWT_SECRET`, `BIOMETRIC_KEYS` (Fernet, comma-separated for rotation — put the new key first), `SEED_DEMO=false`,
  TLS in front of the API, a dedicated DB role for the app with explicit `GRANT USAGE` on schema `biometric` (keep BI/read-replica roles out of it),
  encrypted volumes / managed-Postgres encryption at rest, backups sized for the 3-year retention window.
* **Scale**: indexes exist on station/time access paths; attendance is append-only. Face matching is 1:1 per punch (one template decrypt),
  so 10,000 staff is comfortably within a single API tier + Postgres. Load testing is a Phase 2 exit item.
* **Rollout / support**: assign **one on-site / operational support contact per region** for the initial rollout (kiosk commissioning,
  enrolment drives, KYC clean-up). Store it on the region (*Configuration → Regions → On-site support contact*) so operators can see it.
* **Training**: the dashboard navigation is capability-driven, so each role (Operator, AMO, Vendor, Admin) sees only its screens.
  *Attendance Test Harness* lets trainers demo enrol → punch → reject → duplicate-retry without any device.

## Not in Phase 1 (by design)
Native kiosk/mobile apps, on-device face-embedding model, push/FCM/APNs delivery and buzzer hardware (the outbox + API contract exist),
document file storage (the `file_ref` field holds an object-store key; wire S3/Blob in deployment).
