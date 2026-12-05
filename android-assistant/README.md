# 牌桌助手（Android）

悬浮窗读取牌桌截图 → 上传到电脑端服务识别 → 按名次分值给出前 3 手推荐。

## 构建

需要 JDK 17+、Android SDK（compileSdk 35）。`settings.gradle.kts` 会从 Google / Maven Central 拉取依赖。

```powershell
# 在本目录创建 local.properties，指向本机 SDK
"sdk.dir=C:/path/to/Android/Sdk" | Out-File -Encoding ascii local.properties
gradle assembleDebug
```

产物在 `app/build/outputs/apk/debug/app-debug.apk`。也可以直接下载 Release 附件里的 `zhuoshou-assistant.apk`。

## 使用

1. 电脑启动后端（见仓库根目录 `README-mobile.md`）；
2. APK 首页填写分析服务地址：USB 连接用 `http://127.0.0.1:8013`（配合 `adb reverse tcp:8013 tcp:8011`），Wi-Fi 用 `http://<电脑IP>:8011`；
3. 允许悬浮窗权限与录屏，回到游戏，点悬浮窗的「扫描 / 记牌 / 推荐」。

## 代码结构

- `MainActivity.java` 服务地址配置、权限申请、MediaProjection 授权
- `CaptureService.java` 悬浮窗、截屏、牌局编辑器、请求识别与评分
