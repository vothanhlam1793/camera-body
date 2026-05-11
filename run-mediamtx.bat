@echo off
setlocal

set "ROOT=%~dp0"
set "MTX_EXE=%ROOT%mediamtx\mediamtx.exe"
set "LOG_DIR=%ROOT%logs"
set "OUT_LOG=%LOG_DIR%\mediamtx.out.log"
set "ERR_LOG=%LOG_DIR%\mediamtx.err.log"

if not exist "%MTX_EXE%" (
  echo MediaMTX not found: "%MTX_EXE%"
  exit /b 1
)

if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"

echo Starting MediaMTX...
echo stdout: "%OUT_LOG%"
echo stderr: "%ERR_LOG%"

powershell -NoProfile -ExecutionPolicy Bypass -Command "$out='%OUT_LOG%'; $err='%ERR_LOG%'; if (Test-Path -LiteralPath $out) { Remove-Item -LiteralPath $out -Force -ErrorAction SilentlyContinue }; if (Test-Path -LiteralPath $err) { Remove-Item -LiteralPath $err -Force -ErrorAction SilentlyContinue }; Start-Process -FilePath '%MTX_EXE%' -WorkingDirectory '%ROOT%mediamtx' -RedirectStandardOutput $out -RedirectStandardError $err -WindowStyle Normal"

echo MediaMTX started.
endlocal
