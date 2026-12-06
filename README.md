# guandan-yyy · 掼蛋牌桌助手

项目包括 Android 牌桌助手、电脑端采集监控和浏览器掼蛋对局。手机悬浮窗在开局和出牌轮次截取画面，电脑端监控页展示截图、识别结果与记牌记录。后端也提供 DanKS 出牌推荐接口，按下表评估名次。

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
guandan-nn/           后端、规则引擎、出牌推荐和采集监控
guandan-nn/front/     Vue 网页对局界面
guandan-yolov8/       牌面定位、识别、训练和评测脚本
android-assistant/    Android 截图悬浮窗
dataset-capture/     采集工具、标注、评测结果和第 3 局测试截图
docs/                三份 Codex 会话记录
```

## 快速开始

1. 在 `guandan-nn` 下创建 Python 虚拟环境 `.venv`，安装 `requirements-mobile.txt` 中的依赖。
2. 在 Windows 上运行 `guandan-nn/start-monitor.bat` 启动后端和采集监控页。默认从 8011 端口开始查找可用端口，以脚本输出为准。
3. 安装并打开 Android 助手，通过 USB 运行 `adb reverse tcp:8013 tcp:8011`。如果脚本使用其他端口，替换命令最后的端口。App 地址填写 `http://127.0.0.1:8013`，并允许悬浮窗与录屏权限。
4. 发完牌后点「开局」，每次轮到自己时点「记牌」。在监控页查看对应截图和识别记录。

网页对局需要 Node.js。在 `guandan-nn/front` 执行 `npm ci` 后，运行 `guandan-nn/start.bat`，访问 `http://127.0.0.1:5173/`。

人工采集由 `dataset-capture/run_manual_capture_ui.bat` 启动。发牌前点「开始新局」，发牌后点「开始采集」，结算后点「结束采集」。公开测试样本见 [第 3 局](dataset-capture/test/game_0003)。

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

仓库包含以下两个上游模型，以及 `guandan-yolov8/artifacts/` 下的开局识别字形模型。

| 文件 | 放置路径 | SHA-256 |
|---|---|---|
| `top10_selector_v3_online.pt`（18 MB），来自 [DanKS-Train Releases](https://github.com/Lloomverse/DanKS-Train/releases/tag/v0.1.1) 或 [kakajun/guandan-nn](https://github.com/kakajun/guandan-nn) 的 `models/` | `guandan-nn/models/top10_selector_v3_online.pt` | `91356edfd46ccfd54d03d5ce8bf181d3b31326d5650897a5a3d0c29e1bcedb08` |
| `card_model.onnx`（12 MB），来自 [guandan-yolov8](https://github.com/Mohamed7415/guandan-yolov8) 的 `artifacts/` | `guandan-yolov8/artifacts/card_model.onnx` | `b09a8a82311b5233998b41e7f7a8c1aff7077c89efa00d8d2681daff96f4f7a5` |

下载后可用 `Get-FileHash -Algorithm SHA256 <文件>` 核对。

## 限制

- 识别模型基于《天天爱掼蛋》截图训练，换游戏需重新标注；识别结果应人工核对。
- 看不到其他三家剩牌时由公开记录推算，结果是估计值，不是必胜证明。
- 记牌器级牌列显示黑桃、梅花、方块三个非级牌花色的合计，红桃级牌单独显示在「♥」格；悬浮窗与后台语义一致。
- 手机与电脑的连接：USB 走 `adb reverse`（重插数据线后需重新执行，`start-monitor.bat` 会自动处理）；Wi-Fi 直连需放行后台 TCP 端口与 UDP 8014 发现端口（需管理员权限）。连接断开时助手每 8 秒自动重试寻址。
- 游戏若启用安全截屏（`FLAG_SECURE`），录屏为黑屏，无法识别。
- 模型与游戏素材的权利归上游作者/权利人，请勿用于商业再分发。
