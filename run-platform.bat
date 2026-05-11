@echo off
setlocal

set "ROOT=%~dp0"

echo Starting Node web server...
call "%ROOT%run-node-server.bat"
if errorlevel 1 exit /b 1

echo Waiting 3 seconds for Node server to initialize...
timeout /t 3 /nobreak >nul

findstr /C:"Camera body MVP listening on http://localhost:3000" "%ROOT%logs\node-server.out.log" >nul
if errorlevel 1 echo Warning: node startup line not found yet in logs\node-server.out.log

echo Starting MediaMTX...
call "%ROOT%run-mediamtx.bat"
if errorlevel 1 exit /b 1

echo Waiting 3 seconds for MediaMTX to initialize...
timeout /t 3 /nobreak >nul

findstr /C:"listener opened on :8554" "%ROOT%logs\mediamtx.out.log" >nul
if errorlevel 1 echo Warning: MediaMTX RTSP listener line not found yet in logs\mediamtx.out.log

echo.
echo Platform started.
echo Web home: http://localhost:3000/
echo Camera page: http://localhost:3000/camera
echo Streams page: http://localhost:3000/streams
echo RTSP base: rtsp://localhost:8554/
echo.
echo Flow:
echo 1. Open /camera on phone
echo 2. Start camera and streaming
echo 3. Open /streams on operator PC
echo 4. Open rtsp://localhost:8554/{device_id} in VLC or AI pipeline
echo.
echo Logs folder: "%ROOT%logs"

endlocal
