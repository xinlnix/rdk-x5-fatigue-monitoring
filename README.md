# RDK X5 Intelligent Fatigue Driver Monitoring System

Public verification package for an edge-side driver monitoring prototype on
D-Robotics RDK X5. This repository exposes the runnable interface layer,
configuration examples, module adapters, dashboard, reports and a closed core
runtime artifact.

The private detector source is intentionally not published. The runnable core is
provided as `core/fatigue_detector_py39.pyz`, a Python 3.9 bytecode zipapp
generated from the private detector implementation.

> Chinese documentation: [README_cn.md](README_cn.md).

## Public Package Contents

```text
core/
  fatigue_detector_py39.pyz         Closed detector runtime for CPython 3.9
src/
  cloud_alert_demo_server.py        Public local dashboard and telemetry server
adapters/
  adp_l610_status_to_json.py        ADP-L610 status bridge
  adp_l610_mqtt_uploader.py         ADP-L610 MQTT upload bridge
  gps_serial_to_json.py             GPS serial bridge
  external_module_adapters.py       External module adapter examples
configs/
  *_example.json                    Public JSON input examples
models/
  face_landmarker.task              MediaPipe face landmark model
  hand_landmarker.task              Optional hand landmark model
scripts/
  run_windows_demo.ps1              Windows verification launcher
  run_rdk_demo.sh                   RDK/Linux verification launcher
docs/
  project_report.pdf                Project report
media/
  architecture.png                  Architecture diagram
  software_flow.png                 Software flow
  rest_state.png                    Rest-state machine
```

The private source file `src/eye_state_mediapipe_local.py` is ignored by Git and
is not part of the public repository.

## Features

- Facial landmark based fatigue detection using EAR, PERCLOS, MAR, head pose,
  gaze and nodding evidence.
- Occlusion-aware confidence gating for eye, mouth, reflection, mask-like and
  hand-face occlusion scenarios.
- Driver profile and driving-session records.
- Parking/rest state machine: `DRIVING`, `PARKED_CANDIDATE`, `RESTING`,
  `VALID_REST`, `INVALID_REST`.
- Local dashboard for telemetry review and demo verification.
- Extension interfaces for D-Robotics NodeHub/BPU model outputs, GPS/vehicle
  speed, ADP-L610 communication and flexible sensor inputs.

## Runtime Requirements

- CPython 3.9 for `core/fatigue_detector_py39.pyz`.
- OpenCV, MediaPipe, NumPy, Pillow and pySerial. Install with:

```bash
python3 -m pip install -r requirements.txt
```

The bytecode runtime is version-specific. If you need Python 3.10/3.11, rebuild
or provide a matching core artifact such as `core/fatigue_detector_py310.pyz`,
`core/fatigue_detector.exe`, `core/fatigue_detector.so` or
`core/fatigue_detector.pyd`.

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

The default script uses camera index `0`. Adjust the camera backend, width and
height in the script according to your RDK camera setup.

## Manual Verification

Start the dashboard:

```bash
python3 src/cloud_alert_demo_server.py \
  --host 127.0.0.1 \
  --port 8765 \
  --log data/cloud_alert_demo_events.jsonl
```

Start the detector runtime:

```bash
python3 core/fatigue_detector_py39.pyz \
  --camera 0 \
  --width 640 \
  --height 480 \
  --model models/face_landmarker.task \
  --hand-model models/hand_landmarker.task \
  --telemetry-jsonl data/fatigue_live.jsonl \
  --external-behavior-json configs/external_behavior_example.json \
  --pre-drive-state-json configs/pre_drive_state_example.json \
  --phone-sync-url http://127.0.0.1:8765/api/telemetry \
  --police-upload-url http://127.0.0.1:8765/api/alert \
  --rest-state-url http://127.0.0.1:8765/api/rest/state
```

## Privacy Notice

The public repository excludes private driver databases, face samples, dataset
images, event evidence images, telemetry logs, historical JSONL files and the
private detector source. Use `data/` for local runtime output. Do not commit real
driver face data or vehicle records.

## License

Apache License 2.0. See [LICENSE](LICENSE).
