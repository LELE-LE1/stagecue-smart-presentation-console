param(
    [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$port = 8765
$url = "http://127.0.0.1:$port/"

function Open-ConsolePage {
    if (-not $NoBrowser) {
        Start-Process $url | Out-Null
    }
}

# Reuse an already running StageCue service instead of starting a duplicate listener.
$existing = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
if ($existing) {
    Write-Host "StageCue 已在运行，正在打开电脑控制台：$url"
    Open-ConsolePage
    exit 0
}

$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) {
    throw '未找到 Python 3。请先安装 Python 3 并将 python 加入 PATH。'
}

$log = Join-Path $PSScriptRoot 'server-runtime.log'
$err = Join-Path $PSScriptRoot 'server-runtime.err.log'
Start-Process -FilePath $python.Source `
    -ArgumentList @('-u', 'server.py') `
    -WorkingDirectory $PSScriptRoot `
    -WindowStyle Hidden `
    -RedirectStandardOutput $log `
    -RedirectStandardError $err | Out-Null

$ready = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Milliseconds 300
    try {
        $health = Invoke-RestMethod -Uri "http://127.0.0.1:$port/api/health" -TimeoutSec 2
        if ($health.ok -eq $true) { $ready = $true; break }
    } catch {
        # The Python process is still starting; retry until the timeout.
    }
}

if (-not $ready) {
    throw "StageCue 启动超时，请查看 $err"
}

Write-Host "StageCue 已启动，正在打开电脑控制台：$url"
Open-ConsolePage
