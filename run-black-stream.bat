@echo off
setlocal

set "ROOT=%~dp0"
set "FFMPEG_EXE=%ROOT%ffmpeg_bin\ffmpeg-master-latest-win64-gpl-shared\bin\ffmpeg.exe"
set "LOG_DIR=%ROOT%logs"
set "OUT_LOG=%LOG_DIR%\ffmpeg-black.out.log"
set "ERR_LOG=%LOG_DIR%\ffmpeg-black.err.log"
set "RTSP_URL=rtsp://localhost:8554/black"

if not exist "%FFMPEG_EXE%" (
  echo FFmpeg not found: "%FFMPEG_EXE%"
  exit /b 1
)

if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"

echo Publishing test stream to %RTSP_URL%
echo stdout: "%OUT_LOG%"
echo stderr: "%ERR_LOG%"

start "FFmpeg Black Stream" /D "%ROOT%" cmd /k "\"%FFMPEG_EXE%\" -re -f lavfi -i \"testsrc=size=1280x720:rate=15\" -f lavfi -i \"anullsrc=channel_layout=stereo:sample_rate=44100\" -c:v libx264 -preset veryfast -tune zerolatency -pix_fmt yuv420p -c:a aac -f rtsp -rtsp_transport tcp \"%RTSP_URL%\" 1>>\"%OUT_LOG%\" 2>>\"%ERR_LOG%\""

echo FFmpeg publisher started in a new window.
endlocal
