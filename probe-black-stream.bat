@echo off
setlocal

set "ROOT=%~dp0"
set "FFPROBE_EXE=%ROOT%ffmpeg_bin\ffmpeg-master-latest-win64-gpl-shared\bin\ffprobe.exe"
set "RTSP_URL=rtsp://localhost:8554/black"

if not exist "%FFPROBE_EXE%" (
  echo FFprobe not found: "%FFPROBE_EXE%"
  exit /b 1
)

"%FFPROBE_EXE%" -v error -rtsp_transport tcp -show_entries stream=codec_type,codec_name,width,height -of json "%RTSP_URL%"

endlocal
