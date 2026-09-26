# Local Runner Scripts

Use these batch files from `D:\Dev\CameraBody`.

## One-click start

Run:

- `run-all-black-stream.bat`

This starts MediaMTX first, waits briefly, then starts the FFmpeg publisher, and optionally opens VLC.

## Platform start

Run:

- `run-platform.bat`

This starts:

- the Node web server for `/camera` and `/streams`
- MediaMTX for RTSP service

Use this as the main flow:

1. Run `run-platform.bat`
2. Open `http://localhost:3000/camera` on phone
3. Enter a device ID like `bodycam-01`
4. Press `Start Camera`
5. Press `Start Streaming`
6. Open `http://localhost:3000/streams` on PC
7. Open `rtsp://localhost:8554/bodycam-01` in VLC or your AI pipeline

The `black` stream scripts are only for RTSP pipeline testing.

## Start order

1. `run-mediamtx.bat`
2. `run-black-stream.bat`
3. `open-black-vlc.bat`

If you only want to test whether the RTSP stream exists without VLC, run:

4. `probe-black-stream.bat`

## Logs

All logs are stored in:

- `D:\Dev\CameraBody\logs`

Files:

- `mediamtx.out.log`
- `mediamtx.err.log`
- `ffmpeg-black.out.log`
- `ffmpeg-black.err.log`
- `node-server.out.log`
- `node-server.err.log`

You can open the logs folder with:

- `show-logs.bat`

## Notes

- `run-mediamtx.bat` opens a new command window and keeps it open.
- `run-black-stream.bat` opens a new command window and keeps it open.
- If RTSP does not work, read both `mediamtx` and `ffmpeg` error logs first.
