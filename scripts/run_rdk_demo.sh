#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

PYTHON="${PYTHON:-python3}"
mkdir -p data
CORE_BIN="core/fatigue_detector"
CORE_PYZ="core/fatigue_detector_py39.pyz"

"$PYTHON" src/cloud_alert_demo_server.py \
  --host 0.0.0.0 \
  --port 8765 \
  --log data/cloud_alert_demo_events.jsonl &

SERVER_PID=$!
trap 'kill $SERVER_PID 2>/dev/null || true' EXIT
sleep 1

DETECTOR_ARGS=(
  --camera 0 \
  --width 640 \
  --height 480 \
  --camera-fps 30 \
  --camera-buffer-size 1 \
  --model models/face_landmarker.task \
  --hand-model models/hand_landmarker.task \
  --display-mode window \
  --telemetry-jsonl data/fatigue_live.jsonl \
  --external-behavior-json configs/external_behavior_example.json \
  --pre-drive-state-json configs/pre_drive_state_example.json \
  --phone-sync-url http://127.0.0.1:8765/api/telemetry \
  --police-upload-url http://127.0.0.1:8765/api/alert \
  --rest-state-url http://127.0.0.1:8765/api/rest/state
)

if [[ -x "$CORE_BIN" ]]; then
  "$CORE_BIN" "${DETECTOR_ARGS[@]}"
elif [[ -f "$CORE_PYZ" ]]; then
  "$PYTHON" "$CORE_PYZ" "${DETECTOR_ARGS[@]}"
else
  echo "Missing detector core. Expected $CORE_BIN or $CORE_PYZ." >&2
  exit 1
fi
