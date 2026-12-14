# HRMS Flutter app (kiosk + mobile)

Architecture: [../docs/flutter-architecture.md](../docs/flutter-architecture.md). API contract: [../docs/phase2-api-contract.md](../docs/phase2-api-contract.md).

## Run

```bash
# backend must be running on :8000 (see ../README.md)
flutter run -t lib/main_mobile.dart                     # mobile flavor (also the default lib/main.dart)
flutter run -t lib/main_kiosk.dart                      # kiosk flavor
flutter run -t lib/main_mobile.dart --dart-define=API_BASE_URL=http://192.168.1.20:8000/api   # real phone
```

The default API URL is `http://10.0.2.2:8000/api`, which is the host machine as seen from the Android emulator.
Mobile demo login: `operator@hrms.test` / `Admin@123`. Kiosk: create a device in the dashboard (*Configuration → Devices*)
and paste the `dk_…` key.

After changing `lib/core/storage/app_database.dart`:

```bash
dart run build_runner build --delete-conflicting-outputs
```

## Layout

```
lib/
  main_kiosk.dart / main_mobile.dart   flavor entry points
  app/            config (flavor, base URL), bootstrap, router (auth redirects), theme
  core/
    network/      Dio client, X-Device-Key / Bearer auth, ApiException (FastAPI error parsing, retry rules)
    storage/      secure storage, Drift DB, AES-GCM payload encryption
    sync/         outbox + SyncEngine (batch /attendance/sync, audit responses) + SyncController
    face/         FaceEmbedder interface (TFLite model still to be chosen)
    location/     GPS fix + client-side geo-fence check (mirrors backend/app/geo.py)
    time/         ISO-8601 timestamps with offset (the server rejects naive times)
  features/
    auth/         mobile login, kiosk device activation, session restore (offline-capable)
    home/         kiosk + mobile home screens (capability-driven tiles)
    attendance/   enqueue punches
    audit/        spot-check notifications + responses
    staff/        station roster
    sync_status/  queue size, last sync, rejected/failed items
  shared/         common widgets
```

## Status

Done: project structure, auth (both flavors), API layer, encrypted offline queue + sync engine (unit tested), routing, home screens.
Placeholders: punch camera flow, face embedding model, audit alert UI, enrolment, leave, attendance history.
