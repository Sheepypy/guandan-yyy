# guandan-yyy · 掼蛋牌桌助手

手机悬浮窗读取牌桌画面，电脑端识别牌面并按「我方双上优先」的名次分值给出前 3 手推荐。

| 最终名次 | 期望分 |
|---|---:|
| 我方双上（1、2 名） | +3 |
| 我方 1、3 名 | +2 |
| 我方 1、4 名 | +1 |
| 对方 1、4 名 | -1 |
| 对方 1、3 名 | -2 |
| 对方双上 | -3 |

## 目录

```
guandan-nn/           电脑端服务（规则引擎 + 出牌模型 + 手机接口）
guandan-yolov8/       牌面识别（只保留推理代码）
android-assistant/    手机 App 源码
```

## 快速开始

1. 安装 `guandan-nn` 依赖，按 `guandan-nn/README-mobile.md` 准备模型并启动服务；
2. 手机安装 Release 里的 `zhuoshou-assistant.apk`（或自行编译 `android-assistant`）；
3. USB 连接执行 `adb reverse tcp:8013 tcp:8011`，App 地址填 `http://127.0.0.1:8013`；
4. 回到游戏 → 悬浮窗「扫描」→「推荐」。

## 上游项目与来源

本项目整合了以下公开仓库，**请遵循各自许可**：

| 用途 | 上游仓库 | 许可 |
|---|---|---|
| 规则引擎、Actor-Critic 训练与对局环境 | https://github.com/746505972/guandan | 见仓库说明 |
| 牌桌界面、推荐接口、DanKS 权重（本仓库服务端的基础） | https://github.com/kakajun/guandan-nn | `src/guandan` 为 Apache-2.0，见 `src/guandan/LICENSE`、`NOTICE` |
| 牌面识别模型训练与导出 | https://github.com/Mohamed7415/guandan-yolov8 | 模型基于 Ultralytics YOLOv8（AGPL-3.0），训练图片来自游戏截图 |
| 出牌模型发布 | https://github.com/Lloomverse/DanKS-Train | Apache-2.0 |
| 对局与策略参考 | https://github.com/Choysang/rlcard-guandan 、https://github.com/dashidhy/DanLM 、https://github.com/RichardLoZC/guandan-study 、https://github.com/ckfhwph4pw-art/guandan-assistant 、https://github.com/xushuodawawang/guandan-ai-lab | 各自仓库说明 |

## 模型文件

两个模型是**上游原文件，未做修改**，仓库不重复托管，请从上游下载后放到指定位置：

| 文件 | 放置路径 | SHA-256 |
|---|---|---|
| `top10_selector_v3_online.pt`（18 MB），来自 [DanKS-Train Releases](https://github.com/Lloomverse/DanKS-Train/releases/tag/v0.1.1) 或 [kakajun/guandan-nn](https://github.com/kakajun/guandan-nn) 的 `models/` | `guandan-nn/models/top10_selector_v3_online.pt` | `91356edfd46ccfd54d03d5ce8bf181d3b31326d5650897a5a3d0c29e1bcedb08` |
| `card_model.onnx`（12 MB），来自 [guandan-yolov8](https://github.com/Mohamed7415/guandan-yolov8) 的 `artifacts/` | `guandan-yolov8/artifacts/card_model.onnx` | `b09a8a82311b5233998b41e7f7a8c1aff7077c89efa00d8d2681daff96f4f7a5` |

下载后可用 `Get-FileHash -Algorithm SHA256 <文件>` 核对。

## 限制

- 识别模型基于《天天爱掼蛋》截图训练，换游戏需重新标注；识别结果应人工核对。
- 看不到其他三家剩牌时由公开记录推算，结果是估计值，不是必胜证明。
- 游戏若启用安全截屏（`FLAG_SECURE`），录屏为黑屏，无法识别。
- 模型与游戏素材的权利归上游作者/权利人，请勿用于商业再分发。
