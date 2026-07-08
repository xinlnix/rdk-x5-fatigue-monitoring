# 基于 RDK X5 的智能疲劳驾驶柔性检测系统

这是一个公开验证包，用于展示和验证基于地瓜机器人 RDK X5 的端侧疲劳驾驶检测原型。仓库公开接口层、配置示例、模块适配器、本机看板、报告材料和一个闭源核心运行包。

核心检测源码不公开提交。可运行核心以 `core/fatigue_detector_py39.pyz` 提供，它是由私有检测实现生成的 Python 3.9 bytecode zipapp。

## 公开包内容

```text
core/
  fatigue_detector_py39.pyz         CPython 3.9 闭源检测运行包
src/
  cloud_alert_demo_server.py        本机云端演示与遥测看板
adapters/
  adp_l610_status_to_json.py        ADP-L610 状态桥
  adp_l610_mqtt_uploader.py         ADP-L610 MQTT 上传桥
  gps_serial_to_json.py             GPS 串口转 JSON
  external_module_adapters.py       外部模块适配示例
configs/
  *_example.json                    公开 JSON 输入示例
models/
  face_landmarker.task              MediaPipe 人脸关键点模型
  hand_landmarker.task              可选手部关键点模型
scripts/
  run_windows_demo.ps1              Windows 验证启动脚本
  run_rdk_demo.sh                   RDK/Linux 验证启动脚本
docs/
  project_report.pdf                作品报告
media/
  architecture.png                  系统架构图
  software_flow.png                 软件流程图
  rest_state.png                    有效休息状态机
```

私有源码 `src/eye_state_mediapipe_local.py` 已加入 Git 忽略规则，不属于公开仓库内容。

## 主要功能

- 基于人脸关键点的 EAR、PERCLOS、MAR、Head Pose、Gaze 和点头检测。
- 左右眼独立 EAR 与 PERCLOS 短长窗口统计。
- 嘴部 MAR、哈欠持续时间、疑似口罩和嘴部遮挡状态。
- 遮挡感知通道可信度：眼部、嘴部、头姿、视线可独立降权或进入不可判定状态。
- 驾驶员本地档案：驾驶员 ID、本次驾驶开始时间、本次驾驶时长、上次驾驶结束时间和历史记录。
- 有效休息管理：`DRIVING`、`PARKED_CANDIDATE`、`RESTING`、`VALID_REST`、`INVALID_REST`。
- 本机云端演示页面：实时状态、疲劳颜色、停车模拟、历史记录和事件证据。
- 预留 RDK NodeHub/BPU、ADP-L610、GPS/车速、柔性传感器、PPG/HRV 和方向盘/CAN 接口。

## 运行环境

- `core/fatigue_detector_py39.pyz` 需要 CPython 3.9。
- 依赖 OpenCV、MediaPipe、NumPy、Pillow 和 pySerial：

```bash
python3 -m pip install -r requirements.txt
```

bytecode 运行包和 Python 小版本绑定。如果验证环境是 Python 3.10/3.11，需要重新生成对应版本的核心包，或提供 `core/fatigue_detector.exe`、`core/fatigue_detector.so`、`core/fatigue_detector.pyd` 等平台相关运行文件。

## Windows 快速运行

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\run_windows_demo.ps1
```

启动后浏览器打开：

```text
http://127.0.0.1:8765
```

## RDK X5 / Linux 运行模板

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
bash scripts/run_rdk_demo.sh
```

默认摄像头为 `0`。如使用 MIPI 摄像头、USB 摄像头或视频文件，请根据实际设备修改脚本中的摄像头参数。

## 手动验证

启动看板：

```bash
python3 src/cloud_alert_demo_server.py \
  --host 127.0.0.1 \
  --port 8765 \
  --log data/cloud_alert_demo_events.jsonl
```

启动闭源检测核心：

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

## 隐私与开源说明

本公开仓库不包含真实驾驶员人脸样本、驾驶员数据库、采集数据集、事件证据图、历史 JSONL 日志和私有检测源码。实际运行产生的数据应保存在 `data/` 或本地私有目录中，不建议提交到公开仓库。

## 开源协议

Apache License 2.0，详见 [LICENSE](LICENSE)。
