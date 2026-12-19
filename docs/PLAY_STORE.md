# Publishing Empvanta HRMS on Google Play

Everything needed to go from this repo to a live Play Store listing: one-time setup, the build, and **copy-paste
answers for every Play Console form**. Items in `[square brackets]` are company details only you can fill in.

What is already done in the code:
- release signing from your own upload key, read from `android/key.properties`;
- the `build_aab.ps1` bundle build (obfuscated, versioned);
- unused permissions removed (the app asks only for **camera + location**);
- **account deletion in the app** (Account → Delete my account) and on the web;
- privacy-policy and delete-account pages;
- store graphics.

---

## 0. Before you start (one-time decisions)

| Decision | Recommendation |
|---|---|
| **Developer account type** | **Organisation** (your company). A *personal* account must run a closed test with **12+ testers for 14 days** before it may publish to production, and shows your personal name and address. An organisation account needs a **D-U-N-S number** (free from Dun & Bradstreet, about 1–2 weeks). |
| **Package name** (permanent, can never change after the first upload) | **`com.targeticon.empvantahrms`** (set in `android/app/build.gradle.kts`; iOS bundle id is the same). |
| **Brand name** | "Empvanta" is the name of a real company/website. Publish under it **only if** you own it or have written permission. Otherwise Play can remove the app for impersonation (Metadata / Impersonation policy). |
| **Production server** | The listing must point to a server that stays up 24×7 (Render "Standard" is fine). Turn **`SEED_DEMO` off** in production so demo data is not created, and change the default demo passwords. |

## 1. Create the developer account

1. Go to <https://play.google.com/console/signup> with a company Google account (e.g. `android@[yourcompany.com]`,
   not a personal Gmail).
2. Choose **Organisation**, then enter the D-U-N-S number, legal name and address. They must match D-U-N-S exactly.
3. Pay the **US $25** one-time fee.
4. Complete identity verification: upload a PAN/GST certificate or incorporation document, plus the contact phone
   and email verification. Approval usually takes 1–3 days.

## 2. Fill in the company placeholders

Replace the `[...]` placeholders in:
- `frontend/public/privacy.html`: legal name, address, grievance officer name, privacy email.
- `frontend/public/delete-account.html`: privacy email, legal name.

Push. Render publishes them at:
- Privacy policy: `https://hrms-dashboard-3vqx.onrender.com/privacy.html`
- Account deletion: `https://hrms-dashboard-3vqx.onrender.com/delete-account.html`

(If you put the dashboard on your own domain later, update `lib/features/self_service/presentation/account_sheet.dart`
and the URLs in Play Console.)

## 3. Create the upload key (once, keep it forever)

In PowerShell, in `C:\dev\hrms_app`:
```powershell
keytool -genkey -v -keystore C:\dev\keys\empvanta-upload.jks -keyalg RSA -keysize 2048 -validity 10000 -alias upload
```
(`keytool` is in Android Studio: `& "C:\Program Files\Android\Android Studio\jbr\bin\keytool.exe" ...` if not on PATH.)

Create `C:\dev\hrms_app\android\key.properties` (git-ignored; **never commit it**):
```
storePassword=<the password you chose>
keyPassword=<the password you chose>
keyAlias=upload
storeFile=C:\\dev\\keys\\empvanta-upload.jks
```
**Back up** the `.jks` file and both passwords in the company password manager. If you lose them, Google can reset the
upload key, but only after a support request that takes days.

## 4. Build the app bundle (.aab)

```powershell
powershell -ExecutionPolicy Bypass -File .\build_aab.ps1 -Version 1.0.0 -Build 1
```
Output: `EmpvantaHRMS-1.0.0-1.aab`. For every later upload, increase `-Build` (2, 3, …) and set `-Version` (1.0.1, …).
Keep the `build\symbols` folder for each release; you need it to read crash reports.

Test the release build on a phone before uploading:
- `build_apk.ps1` gives the same code as an APK.
- Check: login, face registration, punch, leave, documents, and Account → Delete my account.

## 5. Create the app in Play Console

**Home → Create app**

| Field | Answer |
|---|---|
| App name | `Empvanta HRMS` |
| Default language | English (India) – en-IN |
| App or game | App |
| Free or paid | Free |
| Declarations | Tick Developer Program Policies and US export laws |

## 6. Set up your app (Dashboard → "Set up your app" tasks)

### 6.1 Privacy policy
`https://hrms-dashboard-3vqx.onrender.com/privacy.html`

### 6.2 App access
Choose **"All or some functionality is restricted"** and add instructions:
```
Name: Employee login
Username: reviewer@hrms.test
Password: Admin@123
Instructions: Sign in with the email and password above. This is an employee attendance app for a company's staff.
Attendance punches are normally allowed only within 200 m of the employee's office; this reviewer account is on
approved "Outdoor duty", so punching works from anywhere. To punch: Home -> Punch IN -> allow camera and location ->
look at the camera, close your eyes for a moment, turn your head, look straight. All other features (leave, calendar,
payslips, documents, feed, people) work without location.
```
On the demo server this account already exists: **reviewer@hrms.test** (employee Arjun Nair, EMP009) with approved
Outdoor Duty until 17 Feb 2027 and no face registered - never use it for your own testing, or the reviewer's face
will not match. For a production server, create the same kind of account:
1. Add the employee and an app login (dashboard → Staff), and activate them.
2. Give them an **approved Outdoor Duty leave** covering the next 2 months (Leave page).

Without the outdoor duty, reviewers outside India cannot punch, and the app may be rejected as "not functional".

### 6.3 Ads
**No**, the app does not contain ads.

### 6.4 Content rating (IARC questionnaire)
- Email: your developer email. Category: **"All other app types"**.
- Answer **No** to everything: violence, sexuality, language, controlled substances, gambling, horror.
- The only Yes: **"Does the app allow users to interact or exchange content?" → Yes** (company feed: posts, comments,
  reactions between employees). The feed is limited to colleagues, so moderation is by the employer.
- Shares location with other users: **No** (only the employer sees punch locations).
- Digital purchases: **No**.

Expected rating: **Everyone / 3+** (IARC), with "Users interact".

### 6.5 Target audience and content
- Target age group: **18 and over** only.
- Appeals to children: **No**.

### 6.6 News app
**No**.

### 6.7 COVID-19 contact tracing
**No**.

### 6.8 Data safety (the most important form)

**Overview**
| Question | Answer |
|---|---|
| Does your app collect or share any of the required user data types? | **Yes** |
| Is all of the user data collected by your app encrypted in transit? | **Yes** (HTTPS) |
| Which methods of account creation does your app support? | **Username and password** (also accounts created by the employer) |
| Do you provide a way for users to request that their data is deleted? | **Yes** |
| Account deletion URL | `https://hrms-dashboard-3vqx.onrender.com/delete-account.html` |

**Data types**: for every row, *Collected = Yes*, *Shared = No* (sharing with your own hosting provider under contract
is not "sharing"), *Processed ephemerally = No*, *Required*. Purposes are listed per row.

| Category → data type | Purpose (tick) | Optional? |
|---|---|---|
| Location → **Precise location** | App functionality, Fraud prevention/security | Required |
| Personal info → **Name** | App functionality, Account management | Required |
| Personal info → **Email address** | Account management, App functionality | Required |
| Personal info → **Phone number** | App functionality, Account management | Required |
| Personal info → **User IDs** (employee ID) | App functionality, Account management | Required |
| Personal info → **Other info** (date of birth, department, designation) | App functionality | Optional |
| Financial info → **Other financial info** (salary, payslips, masked bank account) | App functionality | Required |
| Photos and videos → **Photos** (face photo for verification) | App functionality, Fraud prevention/security | Required |
| Files and docs → **Files and docs** (Aadhaar, PAN, certificates) | App functionality, Account management | Optional |
| Messages → **Other in-app messages** (feed posts and comments) | App functionality | Optional |
| App activity → **Other user-generated content** (leave reasons, regularisation notes) | App functionality | Optional |

Do **not** tick: Contacts, Calendar, Audio, Health, Web browsing, App interactions/analytics, Crash logs, Device IDs,
Advertising ID. The app collects none of these.

### 6.9 Government apps
**No**.

### 6.10 Financial features
**My app doesn't provide any financial features.** Showing payslips is not a financial service.

### 6.11 Health apps
**No** health features.

### 6.12 Permissions (if asked)
The app requests only **Camera** (face verification) and **Location: precise, while in use** (geo-fenced attendance).
No background location, no photo/video storage permission, no SMS/call-log permissions, so no extra declaration forms
should appear.

## 7. Store listing (Grow → Store presence → Main store listing)

**App name** (30 chars max)
```
Empvanta HRMS
```
**Short description** (80 chars max)
```
Face-verified attendance, leave, payslips and HR for your company's employees.
```
**Full description** (4000 chars max)
```
Empvanta HRMS is the employee app for companies that run their HR on Empvanta HRMS. Mark attendance with your face,
apply for leave, see your payslips and stay connected with your team - all from your phone.

SMART ATTENDANCE
• Punch in and out with face verification and a quick liveness check (blink and turn your head)
• Geo-fenced: punches are accepted only at your workplace, or anywhere on approved outdoor duty
• Live hours worked today, your shift timings, and a full attendance history
• Works offline: punches made without signal are saved securely and sent when you reconnect

ATTENDANCE CALENDAR
• Your month at a glance: present, half day, absent, leave, holidays and weekly offs in colour
• Tap any day to see punch times, and request a regularisation for a missed punch

LEAVE
• See every leave balance - casual, sick, earned, unpaid and outdoor duty
• Upcoming holidays are shown while you apply, so you plan around them
• Your manager approves in the app and you see the decision straight away

PAYSLIPS
• Monthly payslips with earnings, deductions, paid days and loss-of-pay details
• Verify your payslip or raise a query with HR before the salary is credited
• Download the PDF anytime

DOCUMENTS
• Keep PAN, Aadhaar, UAN, Class 10 and 12 and degree certificates in one place
• HR verifies them online - no photocopies

TEAM & COMPANY
• Company feed with birthdays, work anniversaries, holidays and announcements
• People directory to find any colleague
• Managers approve leave and regularisation on the go; HR verifies and activates new joiners

NEW EMPLOYEES
• Sign up in minutes: your details, your branch, your face - then upload your documents for HR to verify

PRIVACY & SECURITY
• Face data is stored as an encrypted template and used only to verify your attendance
• Location is read only at the moment you punch - never in the background
• You can request deletion of your account at any time from the app

Empvanta HRMS needs an account from your employer. If your company does not use Empvanta HRMS yet, contact
[sales@yourcompany.com].
```
**Graphics**: all are generated in `hrms_app/store/` by `tool/store_assets.py`.

| Asset | File |
|---|---|
| App icon 512×512 | `store/icon_512.png` |
| Feature graphic 1024×500 | `store/feature_graphic_1024x500.png` |
| Phone screenshots (2–8, 1080×1920) | `store/screenshots/01_home.png` … `08_kyc_detail.png` |
| Tablet screenshots | optional; skip (the app is phone-first) |

**Categorisation**: App category **Business**. Tags: *Attendance*, *HR management*, *Productivity*.
**Contact details**: email `[support@yourcompany.com]` (public), website `[https://yourcompany.com]`, phone optional.

## 8. Release

1. **Testing → Internal testing → Create new release.** On first use, accept **Play App Signing** (recommended;
   Google keeps the app signing key, you keep the upload key).
2. Upload `EmpvantaHRMS-1.0.0-1.aab`.
   - Release name: `1.0.0 (1)`.
   - Release notes: `First release: face attendance, leave, payslips, documents, feed.`
3. Add testers (email list, e.g. HR and a few employees), then **Save → Review release → Start rollout**. Testers
   install from the opt-in link within minutes. No review is needed for internal testing.
4. *Personal accounts only*: **Closed testing** with **12+ testers who stay opted in for 14 days**, then
   **Apply for production** (answer the short questionnaire about your testing).
5. **Production → Create new release.** Promote the tested build, pick **Countries: India** (add others later), then
   **Start rollout to production**.
6. Review takes about **1–7 days** for a new app. Watch the **Publishing overview** and the developer email.

## 9. After launch

- **Updates:** bump `-Build`, run `build_aab.ps1`, create a new release (staged rollout 20% → 100% is safest).
- **Target API:** Google raises the required Android target every August (currently 36 here). Upgrade Flutter
  yearly, or updates will be blocked.
- **Android vitals:** watch crashes and ANRs in Play Console (upload `build\symbols` if asked for obfuscation maps).
- **Policy emails:** reply within the deadline they give. Common ones: Data safety mismatch, missing reviewer access
  (keep the reviewer account working and on outdoor duty), privacy-policy URL down.

## Common rejection reasons for this kind of app, and how we avoid them

| Reason | Status |
|---|---|
| Reviewer cannot log in or the app "doesn't work" (geo-fence) | Reviewer login + approved outdoor duty (6.2) |
| Unused sensitive permissions (photos, phone, mic) | Removed from the manifest |
| No in-app account deletion for in-app sign-up | Account → Delete my account, plus web form |
| Privacy policy missing biometric/location details | Covered in `privacy.html` (sections 2–3) |
| Data safety form does not match behaviour | Table in 6.8 matches what the app does |
| Impersonation (using another company's brand) | Confirm you own or are licensed for "Empvanta" (step 0) |
| App only works for one company and has no explanation | The description states an employer account is needed |
