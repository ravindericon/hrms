# HRMS Demo Guide — step by step

**Who this is for:** the person giving the demo. Every step says **where to go** (left menu / tab) and **what to click**.
**Time:** about 40 minutes in total. Each Part can also be shown on its own.
**Scope:** Phase 1 (web platform). The kiosk and mobile apps are Phase 2. Today they are simulated by the *Attendance Test Harness* page, which calls the same API the apps will use.

Bold text = the exact label on screen. `Code` = something you type.

---

## 0. Get ready (do this 15 minutes before)

1. Start PostgreSQL (Windows service `postgresql-x64-18`).
2. Backend: open a terminal.
   ```
   cd E:\2026\HRM\backend
   python -m alembic upgrade head
   python -m uvicorn app.main:app --port 8000
   ```
   Check http://localhost:8000/health shows `ok`.
3. Frontend: open a second terminal (Node 20).
   ```
   cd E:\2026\HRM\frontend
   npm run dev
   ```
4. Open **http://localhost:5173** in a normal browser window. Open a **private/incognito window** as well. You will be logged in as two different people at once.
5. Optional: keep http://localhost:8000/docs open in a third tab (used once, in Part 5).

### Demo logins (password for all: `Admin@123`)
| Login | Role | What they see |
|---|---|---|
| `superadmin@hrms.test` | Super Admin | everything, including roles |
| `admin@hrms.test` | Admin | everything except role management |
| `central@hrms.test` | Central Admin | all regions |
| `amo@hrms.test` | AMO | only their mapped stations (Noida + Gurugram) |
| `controlroom@hrms.test` | Control Room | only the Noida Control Room stations |
| `operator@hrms.test` | Station Operator | one station (Noida Sector 63) |
| `vendor@hrms.test` | Vendor | only their own staff, read-only |

**Demo data:** 2 regions, 3 control rooms, 3 stations (each with a geo-fence, 3 shifts, 6 staff), 1 AMO mapped to 2 stations.
**Noida Sector 63 geo-fence:** latitude `28.6200`, longitude `77.3800`, radius 150 m. You will use this in Part 4.

**Reset the demo data (optional):** in database `hrms` drop schemas `public` and `biometric`, run `alembic upgrade head`, restart the backend. It reseeds itself.

---

## 1. Opening (1 minute, just talk)

> "Contract staff at our stations mark attendance with their face, at a kiosk in the station or on their own phone inside the station's geo-fence. Every punch is verified **on the server**. Nothing is lost when the network drops. Supervisors can spot-check staff at random. Everything rolls up Station → Control Room → AMO → Region → Central, and each person sees only their own slice. Roles, stations, control rooms and even staff fields are configuration, not code."

---

## 2. Part 1 — Hierarchy and who sees what (6 min)

### 2.1 Show the chain Region → Control Room → Station
1. Go to `http://localhost:5173`. Type `superadmin@hrms.test` and `Admin@123`. Click **Sign in**.
2. Left menu → **Configuration**.
3. Click the tab **Regions**. Point out the list of regions.
4. Click the tab **Control rooms**. Point out each control room belongs to a region.
5. Click the tab **Stations & geo-fence**. Click any station row to open it.
6. In the station form point at two fields:
   - **Control room**: only control rooms of the station's region are offered.
   - **AMO**: one AMO per station.
7. Click **Cancel** (or the ✕) to close it without changing anything.

**Say:** "A station belongs to one control room and has one AMO. That link is what controls who sees it."

### 2.2 Give a control room its own login
1. **Configuration** → tab **Control rooms**.
2. On the Noida control room row click **Users / logins**.
3. Fill in name, email and a password of 8 or more characters. Click **Create login**.
4. The new login appears in the list. **Say:** "Each control room has its own users, and they only see that control room's stations."

### 2.3 Prove the scoping (use the private window)
1. **Private window** → http://localhost:5173 → log in as `amo@hrms.test`.
2. Left menu → **Staff**. Only staff of the AMO's two stations show.
3. Click **Sign out**. Log in as `controlroom@hrms.test` → **Staff**. Only Noida stations show.
4. Click **Sign out**. Log in as `vendor@hrms.test` → **Staff**. Only their own staff, and there is no **+ Add staff** button.

**Say:** "This is enforced on the server for every screen and every export. Hiding a menu is not the security."

### 2.4 Roles are data, not code
1. Back in the **normal window** (superadmin) → **Configuration** → tab **Roles & permissions**.
2. Click any role row. Show it is a list of permissions plus a *scope level* (station / control room / AMO / region / vendor / global).
3. Optional live example: click **+ Role**, give it a name, tick two permissions, click **Save**.

**Say:** "A new kind of dashboard user is one new row here. No code change, no deployment."

---

## 3. Part 2 — Staff and configurable fields (6 min) · log in as `admin@hrms.test`

### 3.1 Add a staff field live
1. **Configuration** → tab **Staff fields**.
2. Click **+ Field**.
3. Key: `uniform_size`. Label: `Uniform size`. Type: **select**. Options: `S, M, L, XL`. Tick the *show in staff list* option. Click **Save**.

**Say:** "Admins add or remove staff fields themselves. No developer needed."

### 3.2 Use it when adding a staff member
1. Left menu → **Staff**.
2. Click **+ Add staff**.
3. Fill the required fields (code, name, contact number, station). Scroll down: **Uniform size** is already on the form.
4. Click **Create**.

### 3.3 Open the staff profile
1. Click the new person in the list.
2. Show the cards: **Additional details** (editable), KYC documents, compliance history.

### 3.4 Bulk upload with bad rows
1. Left menu → **Bulk Upload**.
2. Click **Download template**. Open it and point out the new **Uniform size** column.
3. Fill 3 rows. Make 1 row wrong on purpose (a short phone number, or a station code that doesn't exist).
4. Back on the page choose the file and click **Upload**.
5. Show the result: good rows imported, **bad rows listed with the reason**, and the batch was not aborted.

### 3.5 Remove a field (archive vs delete)
1. **Configuration** → **Staff fields** → on the `uniform_size` row click **Remove**.
2. Explain the two buttons in the dialog:
   - **Archive**: hidden everywhere, data kept, can be re-activated.
   - **Delete permanently**: also erases the stored values.
3. Click **Archive** (or **Cancel** if you want to keep the field for the reports demo).

---

## 4. Part 3 — KYC, face enrolment, activation (4 min)

1. Left menu → **Staff** → open the staff member you just created. Status shows **Pending KYC**.
2. **KYC documents** card → **+ Add document** → choose type (e.g. Aadhaar), enter a number and an expiry date → save.
3. On the new document row click **Verify**.
4. In the face section click **Enroll face**. In the dialog click **Generate test embedding**, then **Enroll**.
   **Say:** "On the kiosk or phone the app sends the face template from the camera. Here we generate one."
5. The page now shows *Face template: Enrolled (encrypted)*.
   **Say:** "Templates are encrypted in a separate, access-restricted store and are never returned by any screen or API."
6. Click **Activate**. Only now can this person punch.

**Say:** "A face never creates an identity. The KYC-verified record is the source of truth. The face is one authentication factor."

---

## 5. Part 4 — Attendance: kiosk, mobile, offline, duplicates (8 min)

> **Outdated:** the *Attendance Test Harness* page was removed from the dashboard (Dec 2026). Punch from the Empvanta HRMS app instead.

**Setup:** in the **private window** log in as `operator@hrms.test` and open **Live Attendance** (it refreshes by itself). In the **normal window** log in as `superadmin@hrms.test` and open **Attendance Test Harness**.

| # | Do this on the Harness page | What to say / expect on Live Attendance |
|---|---|---|
| 1 | Pick station **Noida Sector 63** and a staff member. Click **1. Enrol random test face**. | "Template stored encrypted." |
| 2 | Method **kiosk**. Click **2. Punch with matching face**. | Punch appears within seconds, *accepted*, face score about 1.0. |
| 3 | Click **Punch with a different face**. | *Rejected – face mismatch*. "Rejections are kept. Nothing silently disappears." |
| 4 | Change method to **mobile**. GPS `28.6201` / `77.3801`. Click **2. Punch with matching face**. | Accepted, geo *inside*. |
| 5 | Same, but GPS `28.7000` / `77.5000`. | Rejected – **outside geo-fence**. "The server checks the fence itself. A modified app cannot bypass it." |
| 6 | Mobile with the GPS fields **empty**. | Rejected – no coordinates. |
| 7 | Click **Re-send current client_uuid**. | `duplicate – ignored`, still **one** record. "Offline devices can retry freely. No double counting." |
| 8 | (Just talk) | A kiosk with no network matches on the device, queues the punch and syncs later in a batch. Each queued punch has its own ID, so a retry can never duplicate or lose it. |

Tip: click **New** next to *client_uuid* when you want a fresh punch after a duplicate test.

---

## 6. Part 5 — Audit attendance, the spot check (4 min)

1. Left menu → **Staff** → open a person who has punched IN (from Part 4).
2. Click **Trigger audit attendance**, confirm.
3. Left menu → **Audit Attendance**. The request shows as *pending* with a **Respond by** time.
   **Say:** "A push notification and a kiosk buzzer signal are queued for the Phase 2 apps."
4. To answer it (the apps do this): open http://localhost:8000/docs → click **Authorize** and enter a device key (from **Configuration → Devices → Register device**) → run `POST /api/audit-attendance/{audit_id}/respond`. The status becomes **verified** (right face) or **non-compliant** (wrong face).
5. For a request nobody answers: on **Audit Attendance** click **Run scheduler now** after the window closes. It becomes **timed out**.
   **Say:** "Not responding is itself a compliance record. It is never blank."
6. **Say:** "Random audits also run automatically per station policy. You set probability, response window and minimum gap in **Configuration → System settings**, and they can be overridden per station."

---

## 7. Part 6 — Shifts, leave, reports, compliance (8 min)

### 7.1 Shifts and roster
1. Left menu → **Shifts & Roster**. Pick a station.
2. Show the shifts. Click **Edit policy** to show *rotate every N days* and *weekly off*. Click **Cancel**.
3. Click **Auto-generate** → choose a week → **Generate**. The roster fills in.
4. Click **Manual assign** → pick a person and a shift → save.
   **Say:** "Manual entries are never overwritten by auto-generation. Approved leave is skipped."

### 7.2 Leave
1. Left menu → **Leave**. Click **+ Record leave**, fill in the person and dates, save.
2. On the new row click **Approve**.
3. Click **Reconcile** on the approved row.
4. (Optional) show **Reject**, which asks for a reason.

### 7.3 Reports
1. Left menu → **Reports**. Pick **Station-wise Staff Report**, choose a station, run it.
2. Show the **Control Room** and **AMO** columns, and the custom field you created.
3. Click **Export Excel**, then **Export PDF**.
4. Show two or three more: *Statutory Document Tracking*, *Repetitive Shift*, *Leave Report & Reconciliation* (flags punches during approved leave), *Muster Roll* (then click **Save muster roll**).
   **Say:** "There are 11 reports. A twelfth is one query plus a title. New report types do not need a new module."

### 7.4 KYC and documents overview
1. Left menu → **KYC & Documents**. Show expiring and expired documents. Use the **Excel** / **PDF** buttons to export.

### 7.5 Compliance log
1. Left menu → **Staff** → open a person → click **Blacklist**, type a reason (mandatory), confirm.
2. Left menu → **Compliance Log**. Show the new entry: who, when, reason, station.
3. Go back and click **Whitelist** to restore them. Show that entry too.
   **Say:** "Face-template deletes, role changes, geo-fence changes and settings changes are all logged the same way."

---

## 8. Closing (1 minute)

> "Phase 1 is the full web platform: hierarchy, access, KYC, face-verified attendance API, audit attendance, rosters, leave, reports and the compliance log. Phase 2 is the kiosk and mobile apps. They plug into the API you just saw working. It's documented in `docs/phase2-api-contract.md`."

---

## 9. Loading the real AMOs and control rooms (VPN connected)

Reads the DPR SQL Server database with **SELECT only** and creates Regions, Control Rooms, control-room logins and AMO logins.

```powershell
cd E:\2026\HRM\backend
$env:DPR_HOST="<server>"; $env:DPR_DB="DSA_DPR"; $env:DPR_USER="<read-only user>"; $env:DPR_PASSWORD="<password>"
python scripts/import_from_dpr.py --inspect      # 1. confirm the tables are reachable
python scripts/import_from_dpr.py                # 2. dry run: shows what would happen, writes nothing
python scripts/import_from_dpr.py --apply        # 3. write; temporary passwords go to import_output\new_logins.csv
```
* Safe to re-run (matched by code or email).
* Only **active** AMOs that have stations mapped to them are imported. AMO login and email come from the source system's encrypted columns. Passwords are never read.
* Control-room login email is the control room's own email, or `<LoginId>@hrms.local` when it has none (change with `--email-domain`).
* New logins get a **generated temporary password**, listed once in the CSV. Give them out securely and delete the file.
* Add `--with-stations` to also create the active stations (150 m geo-fence from the source latitude/longitude, inactive if there is none), each linked to its control room and AMO. Without it, stations are linked only if they already exist here with the same code.
* Do not use a read/write database login for this. Use a read-only one.

**If you import the real data before the demo:** the demo records are still there too. Use the imported AMO / control-room logins from the CSV for the "who sees what" step in Part 1, or reset the database (§0) to start clean.

---

## 10. Likely questions

| Question | Answer |
|---|---|
| Can someone punch for a friend? | The server checks the face against the encrypted template of *that* staff member. A different face is rejected and logged. Liveness / anti-spoofing is part of the on-device model in Phase 2. |
| What if the network is down at the station? | Kiosk and phone match locally, queue the event with a unique ID, and sync later. Duplicates are impossible and nothing is lost. |
| Can the phone fake its location? | The server re-checks the coordinates and accuracy against the station's fence. Missing coordinates are rejected. |
| Who can see what? | Station → Control Room → AMO → Region → Central, each only their slice. Vendors see only their staff. Enforced on the server, including exports. |
| Is biometric data safe? | Encrypted at rest in a separate store, never exposed by any API. Deletion needs a reason and is logged. Inactive staff templates are purged automatically. |
| Can we add our own staff fields, roles, stations? | Yes. All are configuration screens, no code change. |
| Reports? | 11 reports, all in Excel and PDF. Adding another is a query plus a title. |
| What is not built yet? | Phase 2: the kiosk and mobile apps (camera capture, on-device matching, offline queue, push/buzzer delivery). The API they use is live. |
| Scale? | Designed for 10,000 users over 3 years. Load testing is part of Phase 2 sign-off. |

## 11. Troubleshooting during the demo

| Symptom | Fix |
|---|---|
| "Invalid credentials" | Demo password is `Admin@123`. If you recreated the database, restart the backend so it reseeds. |
| Dashboard stuck on "Loading…" or network error | Backend is not running on port 8000. `http://localhost:8000/health` should return `ok`. |
| Mobile punch rejected "outside geo-fence" | Use the coordinates in §0. The fence centre and radius are under **Configuration → Stations & geo-fence**. Use **Test point** there to check a coordinate. |
| Punch rejected "staff pending kyc" | Verify a document, enrol a face, then click **Activate** (Part 3). |
| Audit Attendance page is empty | The person needs an IN punch first. Use **Trigger audit attendance** on their profile. |
| A menu item is missing | That role doesn't have the permission. Log in as `superadmin@hrms.test`. |
