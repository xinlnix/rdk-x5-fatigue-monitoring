$ErrorActionPreference = "Stop"
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)

$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONUTF8 = "1"
try { chcp 65001 | Out-Null } catch {}

$python = Join-Path $PWD ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
  $python = "python"
}

$dashboard = "http://127.0.0.1:8765"
$telemetry = Join-Path $PWD "data\fatigue_live.jsonl"
$cloudLog = Join-Path $PWD "data\cloud_alert_demo_events.jsonl"
$corePyz = Join-Path $PWD "core\fatigue_detector_py39.pyz"
$coreExe = Join-Path $PWD "core\fatigue_detector.exe"

New-Item -ItemType Directory -Force -Path (Join-Path $PWD "data") | Out-Null

Start-Process -FilePath $python `
  -ArgumentList @("src\cloud_alert_demo_server.py", "--host", "127.0.0.1", "--port", "8765", "--log", $cloudLog) `
  -WindowStyle Hidden | Out-Null

Start-Sleep -Seconds 1
Start-Process $dashboard

$detectorArgs = @(
  "--camera", "0",
  "--backend", "dshow",
  "--width", "640",
  "--height", "480",
  "--camera-fps", "30",
  "--camera-buffer-size", "1",
  "--model", "models\face_landmarker.task",
  "--hand-model", "models\hand_landmarker.task",
  "--display-mode", "window",
  "--window-width", "1120",
  "--window-height", "660",
  "--compact-window-width", "900",
  "--compact-window-height", "600",
  "--panel-layout",
  "--panel-width", "520",
  "--panel-font-size", "14",
  "--telemetry-jsonl", $telemetry,
  "--external-behavior-json", "configs\external_behavior_example.json",
  "--pre-drive-state-json", "configs\pre_drive_state_example.json",
  "--phone-sync-url", "$dashboard/api/telemetry",
  "--police-upload-url", "$dashboard/api/alert",
  "--rest-state-url", "$dashboard/api/rest/state"
)

if (Test-Path -LiteralPath $coreExe) {
  & $coreExe @detectorArgs
} elseif (Test-Path -LiteralPath $corePyz) {
  & $python $corePyz @detectorArgs
} else {
  throw "Missing detector core. Expected core\fatigue_detector.exe or core\fatigue_detector_py39.pyz."
}
