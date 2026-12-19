$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) {
    throw '未找到 Python 3。请先安装 Python 3 并将 python 加入 PATH。'
}
& $python.Source server.py
