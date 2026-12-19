# StageCue 智能演讲控制台

StageCue 是一个运行在 Windows 电脑上的局域网演讲控制台：在电脑网页选择 .ppt/.pptx 文件，服务端用 PowerPoint 将每张幻灯片渲染成网页图片，电脑端和手机端通过同一份状态实时同步。

## 界面预览

电脑端演讲控制台：

![电脑端演讲控制台界面预览](preview/host-dashboard.png)

手机端遥控器：

![手机端遥控器界面预览](preview/remote-controller.png)

## 启动

最简单的方式是双击 [Start-StageCue.bat](Start-StageCue.bat)。它会自动启动电脑端服务，等待端口就绪后打开电脑控制台网页；如果服务已经运行，则只打开现有控制台，不会重复启动。
手机开启移动热点并打开流量，电脑连接手机热点；或者手机和电脑连接到同一个局域网/Wi‑Fi

手动启动方式：

1. 在电脑上打开 PowerShell，进入本目录。
2. 执行 `.\run.ps1`（或 `python .\server.py`）。
3. 在电脑浏览器打开终端显示的控制台地址，通常是 `http://127.0.0.1:8765/`。
4. 在“选择演示文稿”区域上传 `.ppt` 或 `.pptx`，等待页面显示“已加载”。
5. 手机与电脑连入同一 Wi-Fi，在手机浏览器打开终端显示的 `/remote` 地址，输入电脑页面上的 6 位配对码。手机端会显示电脑刚加载的真实幻灯片。

手机浏览器遥控器与 Android App 都通过局域网连接。若 Windows 防火墙阻止连接，请在防火墙中允许 StageCue 的 TCP 8765 和 UDP 8766 端口，并将远程范围限制为本地子网。服务仅供可信局域网使用，不要转发到公网。

## 功能

- 手机与电脑端显示实时连接状态，配对码每次启动随机生成。
- 上一页、下一页、输入页码跳转、开始和结束放映。
- 黑屏、可拖动激光指示、白板作业内容、操作记录。
- 演讲计时开始、暂停和归零。
- 电脑网页选择 PPT 后，服务端会读取文件、渲染幻灯片图片并同步给电脑网页和手机端。
- 上一页、下一页、跳转页、黑屏、可拖动激光笔、计时和白板均作用于当前选中的 PPT；白板内容会保存到电脑端，可用于布置作业。

## 当前原型边界

网页会读取所选 PowerPoint 文件并渲染真实幻灯片图片。PPT 内部逐步动画不会单独播放；当前页、激光点和白板状态由电脑网页与手机端实时同步。

选择 PPT 后无需再切换 PowerPoint 模式，也不要求 PowerPoint 当前已经打开该文件。电脑网页负责展示渲染后的幻灯片，手机和电脑网页共享当前页码。手机和电脑须在同一局域网，Windows 防火墙需允许 Python 接受专用网络连接。

## 测试

在本目录执行：

```powershell
python -m unittest discover -s tests -v
```

测试覆盖配对、选中文件后的翻页边界、状态切换与 HTTP API；真实集成测试还验证了 PPT 渲染为 PNG、手机读取图片和激光笔状态同步。


## Android 手机 App

原生 Android 工程位于 `phone-android`。应用打开后在局域网自动发现电脑，输入电脑控制台上的 6 位配对码即可连接，无需在手机上输入网址。配对令牌保存在手机上；电脑服务重启后需要重新配对。

在 Android Studio 打开 `phone-android` 工程并构建 Debug APK。Android SDK 首次安装时需在 Android Studio 中接受 SDK 许可。该工程目前是 Android 版本；iPhone 需要另行开发 iOS 客户端。

手机 App 的自动发现使用 UDP 8766，遥控 API 使用 TCP 8765。公用 Wi-Fi 下若 Windows 防火墙拦截，使用管理员 PowerShell 添加仅限本地子网的规则：

```powershell
New-NetFirewallRule -DisplayName 'StageCue LAN TCP 8765' -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8765 -RemoteAddress LocalSubnet -Profile Public
New-NetFirewallRule -DisplayName 'StageCue LAN UDP 8766' -Direction Inbound -Action Allow -Protocol UDP -LocalPort 8766 -RemoteAddress LocalSubnet -Profile Public
```
