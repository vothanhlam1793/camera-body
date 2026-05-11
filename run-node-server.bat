@echo off
setlocal

set "ROOT=%~dp0"
set "NODE_EXE=C:\Program Files\nodejs\node.exe"
set "SERVER_JS=%ROOT%server.js"
set "LOG_DIR=%ROOT%logs"
set "OUT_LOG=%LOG_DIR%\node-server.out.log"
set "ERR_LOG=%LOG_DIR%\node-server.err.log"

if not exist "%NODE_EXE%" (
  echo Node not found: "%NODE_EXE%"
  exit /b 1
)

if not exist "%SERVER_JS%" (
  echo Server file not found: "%SERVER_JS%"
  exit /b 1
)

if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"

echo Starting Node server...
echo stdout: "%OUT_LOG%"
echo stderr: "%ERR_LOG%"

powershell -NoProfile -ExecutionPolicy Bypass -Command "$out='%OUT_LOG%'; $err='%ERR_LOG%'; if (Test-Path -LiteralPath $out) { Remove-Item -LiteralPath $out -Force -ErrorAction SilentlyContinue }; if (Test-Path -LiteralPath $err) { Remove-Item -LiteralPath $err -Force -ErrorAction SilentlyContinue }; Start-Process -FilePath '%NODE_EXE%' -ArgumentList '"%SERVER_JS%"' -WorkingDirectory '%ROOT%' -RedirectStandardOutput $out -RedirectStandardError $err -WindowStyle Normal"

echo Node server started.
endlocal
