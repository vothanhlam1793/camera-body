@echo off
setlocal

set "ROOT=%~dp0"
set "VLC_EXE=%ROOT%vlc\vlc.exe"
set "RTSP_URL=rtsp://localhost:8554/black"

if not exist "%VLC_EXE%" (
  echo VLC not found: "%VLC_EXE%"
  exit /b 1
)

start "VLC Black Stream" /D "%ROOT%vlc" "%VLC_EXE%" "%RTSP_URL%"

endlocal
