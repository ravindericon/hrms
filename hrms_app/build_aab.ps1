# Builds the Play Store bundle (.aab) signed with your upload key. Usage:
#   powershell -ExecutionPolicy Bypass -File .\build_aab.ps1 -Version 1.0.1 -Build 2
# -Build (versionCode) must go up by at least 1 for every upload to Play.
param([string]$Version = "1.0.0", [int]$Build = 1)
$api = "https://hrms-api-r5t6.onrender.com/api"
if (-not (Test-Path "android\key.properties")) {
  Write-Host "android\key.properties is missing - create the upload key first (docs/PLAY_STORE.md, step 3)." -ForegroundColor Red
  exit 1
}
flutter clean
flutter pub get
flutter build appbundle --release -t lib/main_mobile.dart --build-name=$Version --build-number=$Build `
  --dart-define=API_BASE_URL=$api --obfuscate --split-debug-info=build\symbols
if ($LASTEXITCODE -eq 0) {
  Copy-Item "build\app\outputs\bundle\release\app-release.aab" "EmpvantaHRMS-$Version-$Build.aab" -Force
  Write-Host "`nUpload this to Play Console: $(Resolve-Path "EmpvantaHRMS-$Version-$Build.aab")" -ForegroundColor Green
  Write-Host "Keep build\symbols (needed to read crash reports)." -ForegroundColor Yellow
}
