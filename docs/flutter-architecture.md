# HRMS Flutter App — Architecture Plan (Phase 2)

Based on the backend in `backend/` and the contract in `docs/phase2-api-contract.md`.

## 1. One codebase, two flavors

| Flavor | Who uses it | Auth | Backend support today |
|---|---|---|---|
| `kiosk` | Tablet fixed at a station; staff walk up and punch | `X-Device-Key` (device kind `kiosk`) | Complete |
| `mobile` | Phone; punches with GPS, field / outdoor duty, audit responses | `Bearer` token (user login) or `X-Device-Key` (device kind `mobile`) | Partial: staff self-service login is missing (see §9) |

Both share ~80% of the code (API, face pipeline, offline queue, models). Flavors only change the entry point,
auth method, home screen and which features are registered.

```
lib/
  main_kiosk.dart            # flavor entry points
  main_mobile.dart
  app/                       # MaterialApp, router, theme, flavor config, DI bootstrap
  core/
    config/                  # base URL, flavor, env
    network/                 # Dio client, auth interceptor (Bearer / X-Device-Key), error mapping
    storage/                 # secure storage (token, device key), encrypted local DB
    sync/                    # outbox queue + sync engine (attendance + audit responses)
    face/                    # camera -> detect -> crop/align -> embed (TFLite) -> liveness
    location/                # GPS + accuracy, local geo-fence pre-check
    time/                    # timezone-aware timestamps (ISO-8601 with offset)
    utils/
  features/
    auth/                    # login (mobile) / device activation (kiosk)
    attendance/              # punch in/out, result screen, history
    audit/                   # pending spot checks, respond with face
    enrolment/               # face enrol for a pending staff member
    staff/                   # roster of station staff (cached)
    leave/                   # mobile: apply / view leave
    sync_status/             # queue size, last sync, manual retry
    settings/
  shared/                    # widgets, l10n, extensions
```

Each feature: `data/` (API + local DAO + repository impl), `domain/` (entities, repository interface),
`presentation/` (screens, widgets, Riverpod providers).

## 2. Packages

| Concern | Package |
|---|---|
| State / DI | `flutter_riverpod` + `riverpod_generator` |
| Routing | `go_router` (redirects driven by auth state + capabilities) |
| HTTP | `dio` (interceptors for auth, 401 → logout, logging) |
| Models | `freezed` + `json_serializable` |
| Local DB | `drift` on SQLite, encrypted with `sqlcipher_flutter_libs`; key kept in secure storage |
| Secrets | `flutter_secure_storage` (Android Keystore / iOS Keychain) |
| Camera | `camera` |
| Face detection | `google_mlkit_face_detection` (bounding box, landmarks, eye-open/head-pose for liveness) |
| Face embedding | `tflite_flutter` + a MobileFaceNet-style model producing **128 floats** |
| GPS | `geolocator` |
| Connectivity / background | `connectivity_plus`, `workmanager` (periodic sync on mobile) |
| IDs | `uuid` (v4 `client_uuid` per punch) |
| Kiosk mode | `wakelock_plus`, Android lock-task / screen pinning |
| Later | `firebase_messaging` once the backend adds a push worker |

## 3. Network layer

- Base URL per flavor/env (`http://10.0.2.2:8000/api` for the Android emulator on the same machine).
- `AuthInterceptor`: adds `X-Device-Key` (kiosk) or `Authorization: Bearer` (mobile).
- Error mapping (matches backend semantics):
  - `200` + `status: rejected` → business result (show reason, **never retry**).
  - `200` + `duplicate: true` → already recorded; remove from queue.
  - `401` → token/device key invalid → back to login / activation.
  - `403 / 404 / 409 / 422` → payload problem; mark queue item `failed` with message, do not loop.
  - Network error / `5xx` → keep in queue, retry with backoff.
- FastAPI errors: `detail` is a string or a list of `{loc, msg}`; parse both.

## 4. Face pipeline (`core/face`)

```
CameraImage → ML Kit detect (1 face, size/pose checks) → crop + align (eye landmarks) → 112x112
→ TFLite MobileFaceNet → float[128] → L2 normalise → send as face_embedding
```

- The server never sees images, only the embedding; it re-verifies 1:1 with cosine similarity (threshold 0.80).
- **The same model must be used for enrolment and punching on every device.** Pin the model file + version in the app;
  changing it later means re-enrolling everyone. Confirm the model with the backend team (they set `face_embedding_dims=128`).
- Basic liveness (blink / head turn via ML Kit) is client-side only; plan for it, the backend does not check it.
- Run inference in an isolate so the camera preview stays smooth.

## 5. Offline-first sync (`core/sync`)

Encrypted Drift table `outbox`:

| column | notes |
|---|---|
| `client_uuid` (PK) | generated at capture time |
| `kind` | `attendance` / `audit_response` |
| `payload_json` | full request body incl. embedding |
| `captured_at` | device time with offset |
| `state` | `pending` / `sending` / `done` / `rejected` / `failed` |
| `attempts`, `last_error`, `server_result_json` | |

Rules (from the contract):
- Write to the outbox **before** calling the API. Attendance always goes through the outbox, even online.
- Flush with `POST /attendance/sync` (≤ 500 per batch); audit responses one by one to `/audit-attendance/{id}/respond`.
- An item leaves the queue only on a 200 for its `client_uuid`. Retrying is always safe (idempotent).
- Triggers: connectivity regained, app resume, periodic timer (kiosk: every 1–2 min while online), `workmanager` on mobile.
- Always show queue size + last successful sync time.
- Offline punches set `is_offline_captured: true`.

## 6. Feature flows

**Kiosk activation** — admin creates the device in the dashboard (*Configuration → Devices*), the key `dk_…` is shown once →
entered or scanned as a QR on the tablet → stored in secure storage → app loads `GET /stations` (its single station, with
geo-fence) and `GET /staff` (station roster) into the local cache.

**Kiosk punch** — camera always on → face detected → embedding → `POST /face/identify` (online) or local match against
nothing (offline: staff picks their name / enters employee code) → confirm "Are you <name>?" → choose IN/OUT → outbox →
result screen (accepted / rejected reason).

**Mobile punch** — login → GPS fix (reject locally if accuracy > 100 m, pre-check fence with cached `geo_fence` or
`POST /stations/{id}/geofence/check`) → face capture → outbox with `gps_lat/lon/accuracy_m` → result.

**Audit spot check** — kiosk polls `GET /audit-attendance/notifications/pending` every ~30 s → ack → full-screen alert with
countdown to `respond_by` + buzzer sound → staff verifies face → `respond` (`is_offline: true` if queued) →
`verified / non_compliant / timed_out`. On reconnect, poll first and show any request still open.

**Enrolment** (kiosk, operator assisted) — pick a `pending_kyc` staff member → capture 3–5 frames → average embeddings →
`PUT /staff/{id}/face`. Activation remains a dashboard action after KYC verification.

## 7. Security

- Device key, JWT and DB encryption key in `flutter_secure_storage` only.
- Never store photos; drop camera frames after embedding. Embeddings in the outbox are encrypted at rest (SQLCipher).
- Delete outbox rows after `done` (keep a small result log without embeddings).
- HTTPS in every non-local environment; consider certificate pinning for production.
- Kiosk: Android lock-task mode, disable back/home, hidden admin exit with a PIN.

## 8. Build order

1. Project skeleton: flavors, Riverpod, go_router, Dio, env config, theme.
2. Kiosk activation + station/staff cache.
3. Face pipeline proof of concept on a real device (detect → embed → enrol → identify against the local backend).
4. Outbox + sync engine with tests (idempotency, rejected vs error vs retry).
5. Kiosk punch flow end to end.
6. Audit polling + respond (online and offline).
7. Mobile flavor: login, GPS, punch.
8. Mobile extras once the backend supports them: self-service, leave, push.

## 9. Open questions for the backend team

1. **Face model**: which embedding model and version do they expect? Anything producing 128 floats passes validation,
   but enrolment and punching must use the same one.
2. **Staff self-service**: `Staff.user_id` exists and audit respond checks it, but there is no staff role and no endpoint to
   create or link a staff login. Who uses the mobile app, the staff themselves or an operator / supervisor?
3. **Push notifications**: no FCM worker yet, and `devices.push_token` cannot be set by any endpoint. Is polling enough
   for v1?
4. **Offline kiosk identify**: `/face/identify` is server-only. Should kiosks cache station templates for offline
   identification? The backend currently never returns templates, by design.
5. **Document upload**: `file_ref` is only a string; there is no file upload or storage endpoint yet.
6. **Mobile device key vs user token**: when a mobile punch comes from a user token, any user with `attendance.ingest`
   can punch for any staff member in their scope. Confirm this is intended.

---

## Demo build (Nov 2026): user app only

Scope agreed for the demo: **user (mobile) app only**, kiosk later.

- **Face pipeline**
  - **On device:** Google ML Kit face detection plus an active liveness challenge: look, blink, turn the head, look straight. The same ML Kit tracking id must hold for the whole challenge. Then one JPEG is taken (`lib/core/face/face_capture_screen.dart`).
  - **Server:** InsightFace `buffalo_l`, which is SCRFD-10G detection plus ArcFace R50 (WebFace600K), producing 512-d embeddings (`backend/app/face_engine.py`).
  - **Storage and matching:** templates are encrypted in `biometric.face_templates` as before. Matching uses cosine similarity, threshold setting `face_engine_match_threshold` (0.45).
  - **License:** the buffalo_l weights are for non-commercial use only. Production needs a licensed SDK.
- **Location:** staff belong to a station, and the station's `geo_fence` (a circle or polygon) is the allowed area.
  - The app checks the fence before scanning, and the server re-checks on every punch.
  - A mock-GPS punch is recorded as rejected with reason `mock_location`.
- **New API** (`backend/app/routers/me.py`, staff login with role `staff`):
  - `GET /api/me`: profile, station and fence.
  - `PUT /api/me/face`: one-time self-enrolment.
  - `POST /api/me/punch`: photo plus GPS. Idempotent on `client_uuid`; queued in the outbox as `selfPunch`.
  - `GET /api/me/attendance`
  - `POST /api/staff/{id}/app-login`: an admin creates or resets a staff member's app login.
- **Demo data:** `backend/scripts/demo_staff.py` creates `staff@hrms.test / Admin@123`.
  - `--lat/--lon/--radius` moves the station fence.
  - `--reset-face` allows re-enrolment.
