# 牌桌助手

本项目面向腾讯《大掼蛋》，当前提供 Android 悬浮窗记牌器，电脑端提供采集监控以便开发调试。推荐出牌是后续目标。

```text
手机画面 → Android 截图 → 牌面识别 → 出牌记录和记牌器
                              └→ 可选上传 → 电脑监控
```

手机端在开局确认级牌和自己的 27 张手牌，局中直接识别四家的出牌和过牌，更新逐手历史与未见牌统计。识别结果受画面、采集时机、主题及设备影响，完整对局准确率仍需实测。

## 模块文档

| 模块 | 内容 |
| --- | --- |
| [Android 助手](android-assistant/README.md) | 悬浮窗、取帧、端侧构建与运行 |
| [手机记牌链路设计](docs/mobile-card-tracking-design.html) | 自动采集、开局重试、局中识别和计时流程图 |
| [牌面识别与记牌](card-recognition/README.md) | 定位、识别、级牌及记牌时序 |
| [电脑监控](game-server/README.md) | 调试服务、启动和连接 |
| [数据采集](dataset-capture/README.md) | 截图、标注、评测及跨机器恢复 |

`game-server/` 和 `card-recognition/` 原名分别为 `guandan-nn/` 和 `guandan-yolov8/`，现已整理为工作工程的模块。原始训练截图保存在另一台机器。项目演进、当前进展和下一步计划记录在[项目进展](docs/项目进展.md)。

## 代码和模型来源

| 内容 | 本仓库位置及关系 | 上游 |
| --- | --- | --- |
| 牌面模型 | `card-recognition/artifacts/card_model.onnx`：复制的 YOLOv8 ONNX 模型，基于微信小程序《天天爱掼蛋》截图 | [Mohamed7415/guandan-yolov8](https://github.com/Mohamed7415/guandan-yolov8) |
| ONNX 推理 | `card-recognition/scripts/infer_onnx.py`：本机上游 checkout `ea124ec` 的对应文件与本仓库内容哈希一致 | [guandan-yolov8](https://github.com/Mohamed7415/guandan-yolov8) |
| 牌型规则和牌定义 | `game-server/src/guandan/engine/` 保留上游牌型判断和牌定义，供识别补全与记牌使用 | [kakajun/guandan-nn](https://github.com/kakajun/guandan-nn) |
| 级牌 OCR | 依赖 `rapidocr-onnxruntime` 和其 PP-OCRv4 识别模型，Android 构建时取模型 | [RapidOCR](https://github.com/RapidAI/RapidOCR)、[PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) |
| Android 推理 | Gradle 依赖 ONNX Runtime、Chaquopy，Python 依赖 OpenCV/NumPy | [ONNX Runtime](https://github.com/microsoft/onnxruntime)、[Chaquopy](https://chaquo.com/chaquopy/)、[OpenCV](https://github.com/opencv/opencv)、[NumPy](https://github.com/numpy/numpy) |

本项目还新增了 Android 悬浮窗、端侧桥接、牌角及字形识别、记牌、监控和数据采集。`python_rules.py` 在上游基础上有改动，首次导入时已混合部分改动，无法仅凭本仓库历史确定每行来源。

上游规则的许可见 `game-server/src/guandan/LICENSE` 和 `NOTICE`；其他依赖及游戏素材遵循各自许可。牌面 ONNX 模型的 SHA-256 为 `b09a8a82311b5233998b41e7f7a8c1aff7077c89efa00d8d2681daff96f4f7a5`。

## 后续目标

未来根据可信的手牌、级牌和公开行动评估合法出牌。初步目标分值如下：

| 最终名次 | 分值 |
| --- | ---: |
| 我方双上（1、2 名） | +3 |
| 我方 1、3 名 | +2 |
| 我方 1、4 名 | +1 |
| 对方 1、4 名 | −1 |
| 对方 1、3 名 | −2 |
| 对方双上 | −3 |

推荐功能需要先验证识别和公开行动记录的完整性，再进行局面重建、候选生成和独立对局评测。历史策略源码及权重可从同级 `DanKS-Train/` 或[上游项目](https://github.com/Lloomverse/DanKS-Train)重新获取。
