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
pip install -r requirements-mobile.txt
```

## 准备模型

两个模型随仓库提供，可按根目录 `README.md` 的表格核对：

- `guandan-nn/models/top10_selector_v3_online.pt`
- `../guandan-yolov8/artifacts/card_model.onnx`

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
2. 回到游戏，发牌后点悬浮窗「开局」，每次轮到自己时点「出牌」；
3. 打开 `/capture-monitor` 查看截图、识别和记牌记录。Windows 也可直接运行 `start-monitor.bat` 打开监控页。

## 限制与许可

见仓库根目录 `README.md`。
