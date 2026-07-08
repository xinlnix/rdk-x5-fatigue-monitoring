# 基于 RDK X5 的智能疲劳驾驶柔性检测系统

本项目面向营运车辆、长途驾驶和智能座舱安全监测场景，基于地瓜机器人 RDK X5 构建端侧智能疲劳驾驶检测原型。系统通过车内摄像头实时分析驾驶员眼部、嘴部、头部姿态、视线、点头、遮挡和驾驶会话信息，输出疲劳等级、注意力风险、停车休息状态和事件记录。

## 主要功能

- 基于人脸关键点的 EAR、PERCLOS、MAR、Head Pose、Gaze 和点头检测。
- 左右眼独立 EAR 与 PERCLOS 短长窗口统计。
- 嘴部 MAR、哈欠持续时间、疑似口罩和嘴部遮挡状态。
- 遮挡感知通道可信度：眼部、嘴部、头姿、视线可独立降权或进入不可判定状态。
- 驾驶员本地档案：驾驶员 ID、本次驾驶开始时间、本次驾驶时长、上次驾驶结束时间和历史记录。
- 有效休息管理：`DRIVING`、`PARKED_CANDIDATE`、`RESTING`、`VALID_REST`、`INVALID_REST`。
- 本机云端演示页面：实时状态、疲劳颜色、停车模拟、历史记录和事件证据。
- 数据集采集接口：便于后续训练眼嘴遮挡、口罩、手挡脸等小模型。
- 预留 RDK NodeHub/BPU、ADP-L610、GPS/车速、柔性传感器、PPG/HRV 和方向盘/CAN 接口。

## 项目结构

```text
src/
  eye_state_mediapipe_local.py      主检测程序
  cloud_alert_demo_server.py        本机云端演示服务
adapters/
  adp_l610_status_to_json.py        ADP-L610 通信状态桥
  adp_l610_mqtt_uploader.py         ADP-L610 MQTT 上传桥
  gps_serial_to_json.py             GPS 串口转 JSON
  external_module_adapters.py       外部模块适配示例
configs/
  *_example.json                    示例配置
models/
  face_landmarker.task              人脸关键点模型
  hand_landmarker.task              可选手部关键点模型
scripts/
  run_windows_demo.ps1              Windows 本地演示脚本
  run_rdk_demo.sh                   RDK/Linux 演示模板
docs/
  project_report.pdf                作品报告
media/
  architecture.png                  系统架构图
```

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

## NodeHub / BPU 接入方式

当前主程序不把 YOLO、口罩检测、手机检测等重模型直接塞进主循环，而是通过 JSON 进行解耦。NodeHub/BPU 节点可输出如下字段：

```json
{
  "phone": {"detected": false, "confidence": 0.0},
  "mask": {"detected": false, "confidence": 0.0},
  "sunglasses": {"detected": false, "confidence": 0.0},
  "hand_eye": {"detected": false, "confidence": 0.0},
  "hand_mouth": {"detected": false, "confidence": 0.0}
}
```

主程序读取该 JSON 后作为辅助证据参与遮挡、注意力风险和有效休息判断。这样即使外部模型、串口或网络模块异常，也不会拖慢实时摄像头检测。

## 隐私与开源说明

本开源仓库不包含真实驾驶员人脸样本、驾驶员数据库、采集数据集、事件证据图、历史 JSONL 日志和个人路径。实际运行产生的数据应保存在 `data/` 或本地私有目录中，不建议提交到公开仓库。

## 开源协议

Apache License 2.0，详见 [LICENSE](LICENSE)。

