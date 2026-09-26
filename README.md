# Camera Body — CyberCity source collection

This folder consolidates the main CyberCity camera-related source projects for continued team development.

## Project map

| Folder | Purpose | Main entry points |
|---|---|---|
| `01-evidence-exporter/NVLExporterGUI` | Bulk export CyberCity evidence (video, image, audio) by device and date range. | `src/evidence_export_gui.py`, `src/export_all_evidence_by_date.py`, `src/cybercity_client.py` |
| `02-rtsp-restream/restream-gui` | Stable RTSP/restream GUI source recovered from the built release. Uses VLC or FFmpeg to pull streams from CyberCity. | `src/restream_gui.py`, `src/cc_client.py`, `src/restreamer.py` |
| `02-rtsp-restream/mediamtx-server` | FastAPI + MediaMTX restream service. Starts a CyberCity stream, exposes it through local RTSP, and refreshes its source token. | `restream_server.py`, `api.py`, `stream_manager.py` |
| `03-web-stream/web-stream` | Browser viewer: CyberCity RTSP to HLS/WebRTC via FFmpeg/go2rtc. | `app.py`, `cybercity_client.py`, `streamer.py`, `go2rtc_manager.py` |
| `04-shared-sdk/cybercity_sdk` | Reusable CyberCity / Dahua DSS API client implementation. | `client.py` |
| `releases` | Preserved executable release artifacts, not the development source of truth. | `RestreamGUI/RestreamGUI.exe` |

## Important notes

- The original `RestreamGUI.exe` required `cc_client.py` beside the executable. That original file remains inside `releases/RestreamGUI/`; a copy is provided under `restream-gui/src/` for source work.
- Current configuration files may contain environment-specific server addresses and credentials. Before sharing outside the authorized team, replace them with sanitized examples or environment variables.
- Downloaded evidence, packet captures, historical experiments under the workspace's `archive/`, and older build artifacts were deliberately left outside this curated folder.

## Suggested starting points

1. For evidence download/export, begin with `01-evidence-exporter/NVLExporterGUI/README.md`.
2. For stable RTSP behavior, review `02-rtsp-restream/restream-gui/src/restream_gui.py` and `cc_client.py` together.
3. For a service-based RTSP endpoint, review `02-rtsp-restream/mediamtx-server/stream_manager.py`.
