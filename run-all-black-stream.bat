@echo off
setlocal

set "ROOT=%~dp0"

echo Starting MediaMTX first...
call "%ROOT%run-mediamtx.bat"

echo Waiting 5 seconds for MediaMTX to initialize...
timeout /t 5 /nobreak >nul

echo Starting FFmpeg RTSP publisher...
call "%ROOT%run-black-stream.bat"

echo Waiting 5 seconds for stream publish...
timeout /t 5 /nobreak >nul

set /p OPEN_VLC="Open VLC now? (Y/N): "
if /I "%OPEN_VLC%"=="Y" (
  call "%ROOT%open-black-vlc.bat"
)

echo.
echo Done.
echo RTSP URL: rtsp://localhost:8554/black
echo Logs folder: "%ROOT%logs"
echo If stream does not work, run show-logs.bat and inspect mediamtx/ffmpeg error logs.

endlocal
