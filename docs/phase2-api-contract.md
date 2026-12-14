# Phase 2 API contract (kiosk & mobile clients)

Base URL `/api`. Interactive spec: `/docs`. All timestamps ISO-8601 **with timezone offset** (naive values are rejected).
Embeddings are flat float arrays of `face_embedding_dims` (default 128), produced on-device; the server L2-normalises them.

## Authentication
* **Kiosk / registered device:** header `X-Device-Key: dk_…` (issued once by *Configuration → Devices*). Scope = the device station.
  A kiosk device may only submit `capture_method=kiosk`; a mobile-kind device only `mobile`.
* **Dashboard user / staff self-service:** `Authorization: Bearer <token>` from `POST /auth/login`.
* Devices can: submit attendance, respond to audits, list/ack notifications, identify faces, enrol faces, read staff & stations of their station.

## Attendance
`POST /attendance` — single event; `POST /attendance/sync` — `{events:[…≤500]}` for the offline queue.

```json
{ "client_uuid": "uuid-v4 generated on device, one per punch",
  "staff_id": "…", "station_id": "…", "punch_type": "in|out", "capture_method": "kiosk|mobile",
  "captured_at": "2026-03-02T09:30:00+05:30",         // device capture time (kept for offline events)
  "face_embedding": [ … ],
  "client_face_match_score": 0.93,                    // optional, stored for audit, NEVER trusted
  "gps_lat": 28.62, "gps_lon": 77.38, "gps_accuracy_m": 12,   // mobile: mandatory
  "is_offline_captured": true, "shift_id": null }
```
Response (200): `{event_id, client_uuid, status: accepted|rejected, duplicate, reject_reason, face_match_score, face_match_passed, geo_fence_result, shift_id}`
* **Idempotent:** re-sending a `client_uuid` returns `duplicate:true` with the original outcome. Retry freely; delete from the local queue on any 200.
* `rejected` is a *recorded* outcome (`face_mismatch`, `no_face_template`, `outside_geofence`, `gps_missing`, `gps_accuracy_poor`, `staff_<status>`) — show it to the user, do not retry.
* 4xx (`422/404/403`) means the payload itself is invalid (unknown staff/station, naive/future timestamp, bad embedding) — in `/sync` these appear per event as `status:"error"`; one bad event never fails the batch.
* Client-side geo/face pre-checks are UX only; the server re-decides both.

`POST /face/identify {station_id, face_embedding}` → candidate from the station's active roster (kiosk UX). The punch is still verified 1:1.
`POST /stations/{id}/geofence/check {lat, lon}` → pre-validate; `GET /stations` returns `geo_fence` for local caching.

## Enrolment / KYC
`POST /staff` (dashboard) → `PUT /staff/{id}/face {embedding}` → `POST /staff/{id}/documents` → verified by an operator → `POST /staff/{id}/activate`.
Pending-KYC staff cannot punch (rejected `staff_pending_kyc`). Self-onboarding submissions must create staff with `enrolled_via=mobile_self_onboard` so they land in the *KYC & Documents* queue.

## Audit attendance
1. Server creates a request (scheduler or manual) and enqueues notifications (`push`, `kiosk_buzzer`) with `respond_by`.
2. Kiosk polls `GET /audit-attendance/notifications/pending` (buzzer) / push worker delivers; client `POST …/notifications/{id}/ack`.
3. `POST /audit-attendance/{audit_id}/respond`
   `{client_uuid, face_embedding, captured_at, is_offline}` → `response_status: verified | non_compliant | timed_out`.
4. **Offline behaviour (decided):** capture the face immediately, queue `{audit_id, client_uuid, embedding, captured_at}` with `is_offline=true`, and sync on reconnect.
   Valid if `captured_at ≤ respond_by` and it arrives within `audit_offline_grace_minutes` of the deadline; then a request already marked `timed_out` is **upgraded**.
   Otherwise it remains `timed_out`. A kiosk that receives a trigger while offline cannot be told about it — the request simply times out server-side
   (recorded, never null); the kiosk should poll `notifications/pending` on reconnect and show any still-open request.
5. Responses are idempotent on `client_uuid`; a second, different submission for a resolved request returns 409.

## Device-side requirements (decided for Phase 2)
* Secure storage: encrypt cached templates and the offline queue with the OS keystore (Android Keystore / iOS Keychain).
* Minimum kiosk spec (to confirm during Phase 2): Android 9+/iOS 15+ tablet, 3 GB RAM, front camera ≥ 5 MP with autofocus, GPS not required for kiosk.
* Never queue-and-forget: keep an event until a 200 for its `client_uuid` is received; show queue size and last sync time.
