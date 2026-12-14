# Android 助手

## 职责和实现

| 文件或功能 | 职责与状态 |
| --- | --- |
| `MainActivity.java` | 权限、设置与可选监控连接 |
| `CaptureService.java` | 录屏取帧、悬浮窗及采集 |
| `LocalCardDetector.java` | ONNX Runtime 推理 |
| `app/src/main/python/device_game.py` | 端侧识别与记牌桥接 |
| 自动与手动采集 | 支持自动识别开局、画面变化触发，以及手动“开局/记牌”；准确率、耗时和功耗需真机验证 |
| 开发设置 | 首页的“开发者模式”默认关闭，开启后悬浮窗状态会显示桌布颜色比例。“连接电脑监控后台”单独控制截图上传。 |

## 构建

| 构建项 | 要求 |
| --- | --- |
| Android SDK / JDK | compileSdk 35、JDK 17+ |
| CPU 架构 | arm64-v8a |
| 环境 | Python 3.10、Gradle、依赖网络 |
| 依赖 | Chaquopy、NumPy、OpenCV、Android ONNX Runtime |
| 共享代码与模型 | 同级 `card-recognition/` 和 `game-server/` |
| 默认级牌 OCR 模型 | `game-server/.venv/Lib/site-packages/rapidocr_onnxruntime/models/ch_PP-OCRv4_rec_infer.onnx` |
| Gradle 属性 | `levelOcrModel` 指定 OCR 模型，`deviceBuildPython` 指定构建 Python |

在 `android-assistant/local.properties` 中配置本机 SDK 和 Python 3.10 路径。Windows 可用 `py -3.10 -c "import sys; print(sys.executable)"` 查询解释器位置。

```properties
sdk.dir=D:/Java/sdk
deviceBuildPython=D:/Python/Python310/python.exe
```

然后在 Android Studio 构建，或从 `android-assistant/` 运行：

```powershell
.\gradlew.bat assembleDebug
```

产物通常为 `app/build/outputs/apk/debug/app-debug.apk`。需要时使用 `-PlevelOcrModel=...` 和 `-PdeviceBuildPython=...` 指定本机路径。APK 默认不纳入 Git。

## 使用与连接

允许悬浮窗和录屏权限，进入牌桌后按实际界面操作。电脑调试需启用监控并连接服务，见[电脑监控](../game-server/README.md)。安全截屏可能导致画面不可用；游戏主题、分辨率或牌面变化也可能影响识别。

## 本局历史

点击悬浮窗的「历史」，再点「自己 / 下家 / 对家 / 上家」切换座位。列表按最新行动在前排列，显示牌面、过牌和部分未识别的动作。记录保存在当前会话，新开局或结束助手后清空。

## 自动记牌与耗时日志

| 场景 | 当前行为 |
| --- | --- |
| 自动采样 | 系统送来新画面时检查是否已距上次采样至少 80 毫秒。待机时判为牌桌才采样手牌区域。 |
| 自动开局与重试 | 从检测到手牌出现起超过 1200 毫秒，且当前手牌采样变化较小时，请求后续有效帧。开局失败后回到待机，重新检测手牌并计时。 |
| 局中记牌 | 检测到桌面变化后至少等待 160 毫秒，满足条件时直接使用当前帧识别四家的出牌和状态。级牌区域明显变化时重新 OCR。 |
| 取帧与后台处理 | 开局及手动采集通过新帧回调取得画面。帧回调复制画面，后台负责 JPEG 编码和识别。 |

完整的状态分支、取帧超时和计时口径见[手机记牌链路设计](../docs/mobile-card-tracking-design.html)。

使用 `adb logcat -s CardTiming:I '*:S'` 查看每次开局或出牌的分段耗时，单位为毫秒。

| 字段 | 含义 |
| --- | --- |
| `frame_wait_ms` / `frame_copy_ms` / `jpeg_ms` | 等帧、图片复制与编码 |
| `queue_ms` / `model_init_ms` / `cold_start` | 截图复制后到后台开始编码的排队时间、模型初始化耗时及是否首次加载 |
| `python` | JPEG 解码、OCR、牌面检测、手牌、桌面、规则和记牌分段；`hand_reused` 和 `level_reused` 表示本帧复用整手牌或级牌，`hand_glyph_cache_hits` 是重新读牌时复用的点数或花色匹配次数；`table_rows_reused` 列出本帧复用牌面的座位 |
| `card_onnx_ms` / `ocr_onnx_ms` | ONNX Runtime 推理，包含在对应 Python 阶段中 |
| `local_total_ms` / `ui_apply_ms` / `end_to_ui_ms` | 本地处理、界面状态应用和从触发到界面应用的总耗时 |
| `last_change_to_ui_ms` | 自动记牌从最近一次采样到桌面变化至界面应用的耗时，包含稳定等待 |
| `surface_reconnected` | 本次取帧是否触发 Surface 恢复 |

这些阶段存在包含关系，不能直接相加。界面耗时仅统计控件更新调用，不代表屏幕实际呈现的帧时间。
