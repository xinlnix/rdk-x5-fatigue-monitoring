# RDK X5 Intelligent Fatigue Driver Monitoring System

An edge-side driver monitoring prototype for D-Robotics RDK X5. The system uses an in-cabin camera to estimate eye closure, PERCLOS, yawning, head pose, gaze/attention risk, occlusion state, driver sessions, parking/rest validity, and local cloud dashboard telemetry.

> 中文说明见 [README_cn.md](README_cn.md).

## Features

- Facial landmark based fatigue detection using EAR, PERCLOS, MAR, head pose, gaze and nodding evidence.
- Occlusion-aware confidence gating for eye, mouth, reflection, mask-like and hand-face occlusion scenarios.
- Driver profile and driving-session records: driver ID, current drive start time, current duration, previous drive end time and history.
- Parking/rest state machine: `DRIVING`, `PARKED_CANDIDATE`, `RESTING`, `VALID_REST`, `INVALID_REST`.
- Local dashboard for demo and telemetry review.
- Dataset collection hooks for later eye/mouth/occlusion model training.
- Extension interfaces for D-Robotics NodeHub/BPU model outputs, GPS/vehicle speed, ADP-L610 4G communication, flexible pressure/respiration sensors and PPG/HRV.

## Repository Layout

```text
src/
  eye_state_mediapipe_local.py      Main fatigue monitoring program
  cloud_alert_demo_server.py        Local dashboard and telemetry server
adapters/
  adp_l610_status_to_json.py        ADP-L610 status bridge
  adp_l610_mqtt_uploader.py         ADP-L610 MQTT upload bridge
  gps_serial_to_json.py             GPS serial bridge
  external_module_adapters.py       External module adapter examples
configs/
  *_example.json                    JSON input examples
models/
  face_landmarker.task              MediaPipe face landmark model
  hand_landmarker.task              Optional hand landmark model
scripts/
  run_windows_demo.ps1              Windows local demo
  run_rdk_demo.sh                   RDK/Linux demo template
docs/
  project_report.pdf                Project report
media/
  architecture.png                  Architecture diagram
```

## Quick Start on Windows

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\run_windows_demo.ps1
```

Open the local dashboard:

```text
http://127.0.0.1:8765
```

## Quick Start on RDK X5 / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
bash scripts/run_rdk_demo.sh
```

The default script uses camera index `0`. Adjust the camera backend, width and height in the script according to your RDK camera setup.

## NodeHub / BPU Extension

This repository keeps the core fatigue logic independent from heavy object-detection models. A NodeHub/BPU module can write detection results to `configs/external_behavior_example.json` or a runtime JSON file with fields such as:

```json
{
  "phone": {"detected": false, "confidence": 0.0},
  "mask": {"detected": false, "confidence": 0.0},
  "sunglasses": {"detected": false, "confidence": 0.0},
  "hand_eye": {"detected": false, "confidence": 0.0},
  "hand_mouth": {"detected": false, "confidence": 0.0}
}
```

The main program reads this JSON and uses it as auxiliary evidence. This avoids blocking the real-time camera loop when a model, serial port or network module fails.

## Privacy Notice

The public repository intentionally excludes private driver databases, face samples, dataset images, event evidence images, telemetry logs and historical JSONL files. Use `data/` for local runtime output. Do not commit real driver face data or vehicle records.

## License

Apache License 2.0. See [LICENSE](LICENSE).

