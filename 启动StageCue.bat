@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-stagecue.ps1"
if errorlevel 1 (
  echo.
  echo StageCue 启动失败，请查看上面的错误信息。
  pause
)
endlocal
