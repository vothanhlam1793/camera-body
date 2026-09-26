@echo off
setlocal

set "ROOT=%~dp0"
set "LOG_DIR=%ROOT%logs"

if not exist "%LOG_DIR%" (
  echo Log directory not found: "%LOG_DIR%"
  exit /b 1
)

echo Logs in: "%LOG_DIR%"
dir /b "%LOG_DIR%"

echo.
echo Open logs folder? Press any key to continue.
pause >nul
start "Logs" "%LOG_DIR%"

endlocal
