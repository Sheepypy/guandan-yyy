# 掼蛋牌桌助手（移动端后端）

手机 APK「牌桌助手」的电脑端服务：识别手机截图里的牌面，按「我方双上优先」的名次分值
（双上 +3 / 1、3 名 +2 / 1、4 名 +1，反之负分）给出前 3 手推荐。

## 文件

- `guandan-nn/` 规则引擎、出牌模型与手机接口；必须与 `guandan-yolov8/` 同级
- `guandan-yolov8/artifacts/card_model.onnx` 牌面识别模型
- `牌桌助手.apk` 手机端

## 安装依赖

```powershell
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install fastapi uvicorn pydantic numpy "opencv-python-headless<4.12" onnxruntime
```

## 恢复模型文件

模型权重以 4 MB 分片提交在 `guandan-nn/models/parts/` 和 `guandan-yolov8/artifacts/parts/`。
第一次运行前执行：

```powershell
powershell -ExecutionPolicy Bypass -File .ssemble-models.ps1
```

## 启动

```powershell
cd guandan-nn
python run_server.py
```

默认监听 `127.0.0.1:8011`。

### USB 连接（推荐）

```powershell
adb reverse tcp:8013 tcp:8011
```

APK 内「分析服务地址」保持 `http://127.0.0.1:8013`。

### Wi-Fi 连接

```powershell
$env:HOST = "0.0.0.0"; python run_server.py
```

APK 地址改成 `http://<电脑局域网IP>:8011`，并允许防火墙放行 8011。

## 使用

1. 安装 APK，允许「悬浮窗」和「录屏」；
2. 回到游戏，悬浮窗点「扫描」识别手牌，或「记牌」手动录入起手牌、级牌、公开出牌；
3. 轮到你时点「推荐」，显示 3 手候选及名次期望分、粗略胜率。

## 限制

- 识别模型基于《天天爱掼蛋》界面截图训练，换游戏可能要重新标注；识别结果应人工核对。
- 真实对局看不到其他三家剩牌时，程序用公开出牌推测未知手牌，结果是估计值，不是必胜证明。
- 若游戏启用安全截屏（`FLAG_SECURE`），录屏会是黑屏，无法识别。

## 许可

`guandan-nn/src/guandan` 为 Apache-2.0（见其 LICENSE、NOTICE）。识别模型基于
Ultralytics YOLOv8（AGPL-3.0），并使用了游戏截图作为训练数据，第三方权利未授予，
请勿公开再分发模型文件或游戏素材。
