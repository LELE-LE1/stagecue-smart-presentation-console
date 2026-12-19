$ErrorActionPreference = 'Stop'

$androidSdk = $env:ANDROID_SDK_ROOT
if (-not $androidSdk) { $androidSdk = $env:ANDROID_HOME }
if (-not $androidSdk) { $androidSdk = Join-Path $env:LOCALAPPDATA 'Android\Sdk' }
if (-not (Test-Path -LiteralPath (Join-Path $androidSdk 'platforms\android-35\android.jar'))) {
    throw "未找到 Android SDK Platform 35（$androidSdk）。请在 Android Studio 的 SDK Manager 中安装 Android 15 / API 35，或设置 ANDROID_SDK_ROOT。"
}
$env:ANDROID_SDK_ROOT = $androidSdk
if (-not $env:ANDROID_HOME) { $env:ANDROID_HOME = $androidSdk }

& (Join-Path $PSScriptRoot 'gradlew.bat') --no-daemon assembleDebug
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$apk = Join-Path $PSScriptRoot 'app\build\outputs\apk\debug\app-debug.apk'
Write-Host "APK 已生成：$apk"
