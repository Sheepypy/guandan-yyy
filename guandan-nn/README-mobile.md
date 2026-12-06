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

默认监听 `0.0.0.0:8011`，USB 和 Wi-Fi 都可连。

### USB 连接（推荐）

电脑双击 `start-monitor.bat`：启动后台后自动执行 `adb reverse tcp:8013 tcp:<端口>`，
APK 内「分析服务地址」保持 `http://127.0.0.1:8013`，或直接点「测试连接」让 APK 自动寻址。
手动方式：

```powershell
adb reverse tcp:8013 tcp:8011
```

### Wi-Fi 连接

手机与电脑同一局域网时，APK 点「测试连接」会通过 UDP 广播（端口 8014）自动发现电脑后台，无需手填地址。
`start-monitor.bat` 会自动放行防火墙端口；手动放行需以管理员身份执行一次：

```powershell
netsh advfirewall firewall add rule name="Guandan capture service 8011" dir=in action=allow protocol=TCP localport=8011
netsh advfirewall firewall add rule name="Guandan capture discovery" dir=in action=allow protocol=UDP localport=8014
```

## 使用

1. 安装 APK，允许「悬浮窗」和「录屏」；
2. 回到游戏，发牌后点悬浮窗「开局」，每次轮到自己时点「记牌」；
3. 打开 `/capture-monitor` 查看截图、识别和记牌记录。Windows 也可直接运行 `start-monitor.bat` 打开监控页。

## 限制与许可

见仓库根目录 `README.md`。
