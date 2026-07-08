# NodeHub 提交说明

## 建议填写信息

项目名称：

```text
基于 RDK X5 的智能疲劳驾驶柔性检测系统
```

项目简介：

```text
本项目基于地瓜机器人 RDK X5 构建端侧智能疲劳驾驶检测系统。系统通过车内摄像头实时分析驾驶员左右眼 EAR、PERCLOS、嘴部 MAR、头部姿态、视线、点头和遮挡状态，输出疲劳等级、注意力风险、驾驶员会话和有效休息记录。项目预留 NodeHub/BPU、ADP-L610、GPS、柔性传感器和云端上传接口，可扩展为视觉、车辆状态与柔性传感融合的车端安全监测应用。
```

关键词：

```text
RDK X5, NodeHub, 疲劳驾驶, PERCLOS, EAR, MAR, 驾驶员监测, 有效休息, ADP-L610, GPS
```

开源仓库地址：

```text
填入 GitHub 仓库 URL
```

运行环境：

```text
RDK X5 / Ubuntu 22.04 / Python 3.10+
Windows 10/11 / Python 3.11 也可用于本地演示
```

主要依赖：

```text
opencv-python, mediapipe, numpy, pillow, pyserial
```

## 上传前检查

- 仓库中不包含真实驾驶员人脸样本。
- 仓库中不包含 `driver_face_data/`、`dataset_collection/`、`event_evidence/`。
- 仓库中不包含历史 JSONL、CSV、日志和数据库。
- README 中包含安装、运行、目录结构和隐私说明。
- `docs/project_report.pdf` 可作为项目说明材料。
- `media/` 中包含架构图，可用于 NodeHub 展示。

