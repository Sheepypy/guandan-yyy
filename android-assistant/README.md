# 牌桌助手（Android）

悬浮窗将牌桌截图上传到电脑端留档，后台异步识别手牌和桌面候选牌。

## 构建

需要 JDK 17+、Android SDK（compileSdk 35）。`settings.gradle.kts` 会从 Google / Maven Central 拉取依赖。

```powershell
# 在本目录创建 local.properties，指向本机 SDK
"sdk.dir=C:/path/to/Android/Sdk" | Out-File -Encoding ascii local.properties
gradle assembleDebug
```

产物在 `app/build/outputs/apk/debug/app-debug.apk`。也可以直接下载 Release 附件里的 `zhuoshou-assistant.apk`。

## 使用

1. 电脑双击 `guandan-nn/start-monitor.bat`，启动后端并打开监控页（依赖安装见 `guandan-nn/README-mobile.md`）；
2. APK 首页填写分析服务地址：USB 连接用 `http://127.0.0.1:8013`（配合 `adb reverse tcp:8013 tcp:<后台端口>`），后台端口以脚本输出为准；
3. 允许悬浮窗权限与录屏，回到游戏，发牌后点悬浮窗的「开局」，每次轮到自己时点「出牌」。点悬浮窗的「关闭」或通知栏的「停止」结束录屏。
4. 在脚本打开的监控页 查看最近一局的开局、出牌轮次、图片路径和识别结果。默认保存在 `guandan-nn/mobile-captures`。

默认从 8011 开始检查端口，遇到其他服务占用会尝试后续端口。也可以运行 `start-monitor.bat 8020` 指定端口。

## 代码结构

- `MainActivity.java` 服务地址配置、权限申请、MediaProjection 授权
- `CaptureService.java` 半透明悬浮窗、截屏和识别请求
