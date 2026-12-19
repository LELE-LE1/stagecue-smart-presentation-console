# StageCue Android 手机遥控器

原生 Android 工程。打开应用后输入电脑控制台显示的 6 位配对码，应用会在同一局域网自动发现电脑并配对，无需在手机上输入网址。

## 生成 APK

在 PowerShell 中进入本目录后运行：

```powershell
.\build-apk.ps1
```

脚本会使用 `ANDROID_SDK_ROOT` / `ANDROID_HOME` 指定的 SDK；未设置时会检查默认的 Android SDK 路径。工程采用 Android API 35、Gradle 8.9 和 Android Gradle Plugin 8.7.3。APK 输出在 `app\build\outputs\apk\debug\app-debug.apk`。

## 连接要求

电脑端 StageCue 要保持运行，手机和电脑需处于可互相访问的同一局域网。App 使用 UDP 8766 自动发现电脑，使用 TCP 8765 配对和控制。如果 Windows 公用网络防火墙拦截，管理员 PowerShell 执行：

```powershell
New-NetFirewallRule -DisplayName 'StageCue LAN TCP 8765' -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8765 -RemoteAddress LocalSubnet -Profile Public
New-NetFirewallRule -DisplayName 'StageCue LAN UDP 8766' -Direction Inbound -Action Allow -Protocol UDP -LocalPort 8766 -RemoteAddress LocalSubnet -Profile Public
```

Guest Wi-Fi 或校园网络的设备隔离功能会阻止手机与电脑互访。

## 当前范围

本工程是 Android 版；iPhone 需要独立的 iOS 客户端。应用保存配对会话，电脑端重启并刷新配对码后需重新配对。

