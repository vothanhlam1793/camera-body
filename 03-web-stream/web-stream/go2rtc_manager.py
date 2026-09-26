# -*- coding: utf-8 -*-
"""
go2rtc Manager - quan ly tien trinh go2rtc va goi REST API cua no.

go2rtc API chay tai http://127.0.0.1:1984
- POST /api/streams?name=<name>&src=<rtsp_url>  -> them stream
- DELETE /api/streams?name=<name>               -> xoa stream
- GET  /api/streams                             -> list streams
- GET  /api/streams?name=<name>                 -> thong tin 1 stream

Player URL (WebRTC): http://localhost:1984/stream.html?src=<name>
Player URL (HLS)   : http://localhost:1984/api/stream.m3u8?src=<name>
Player URL (MSE)   : http://localhost:1984/api/stream.mp4?src=<name>
"""
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Optional

import requests

GO2RTC_API = "http://127.0.0.1:1984"
GO2RTC_EXE = Path(__file__).resolve().parent / "go2rtc.exe"
GO2RTC_CFG = Path(__file__).resolve().parent / "go2rtc.yaml"

# Ten stream duy nhat dung trong app (single-camera)
STREAM_NAME = "camera"

_SLUG_RE = re.compile(r"^[a-zA-Z0-9_\-]{1,64}$")


class Go2RtcManager:
    """
    Quan ly 1 tien trinh go2rtc.exe chay nen.
    Flask app goi add_stream / remove_stream / stream_info.
    """

    def __init__(self):
        self._proc: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()
        self._log_lines: list[str] = []
        self._started = threading.Event()

    # ── Process lifecycle ─────────────────────────────────────────────────────
    def start_process(self) -> bool:
        """Khoi dong go2rtc.exe neu chua chay. Tra ve True neu thanh cong."""
        with self._lock:
            if self._proc and self._proc.poll() is None:
                return True  # da chay roi

            if not GO2RTC_EXE.exists():
                raise FileNotFoundError(
                    f"Khong tim thay go2rtc.exe tai {GO2RTC_EXE}. "
                    "Hay tai go2rtc_win64.zip va giai nen vao thu muc web-stream/."
                )

            self._log_lines.clear()
            self._started.clear()

            creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            self._proc = subprocess.Popen(
                [str(GO2RTC_EXE), "-config", str(GO2RTC_CFG)],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                creationflags=creationflags,
                cwd=str(GO2RTC_EXE.parent),
            )
            threading.Thread(target=self._read_output, daemon=True).start()

        # Cho API san sang (toi da 10s)
        return self._wait_api(timeout=10)

    def stop_process(self):
        with self._lock:
            if self._proc and self._proc.poll() is None:
                try:
                    self._proc.terminate()
                    self._proc.wait(timeout=5)
                except Exception:
                    try:
                        self._proc.kill()
                    except Exception:
                        pass
            self._proc = None

    def is_running(self) -> bool:
        with self._lock:
            return self._proc is not None and self._proc.poll() is None

    def ensure_running(self) -> bool:
        """Kiem tra va tu dong restart neu bi chet."""
        if not self.is_running():
            return self.start_process()
        return True

    # ── Stream API ───────────────────────────────────────────────────────────
    def add_stream(self, name: str, rtsp_url: str, timeout: float = 8.0) -> bool:
        """
        Them stream vao go2rtc.
        go2rtc bat dau keo RTSP ngay khi co viewer dau tien (lazy connect).
        """
        if not _SLUG_RE.match(name):
            raise ValueError(f"Ten stream khong hop le: {name!r}")

        self.ensure_running()
        try:
            r = requests.put(
                f"{GO2RTC_API}/api/streams",
                params={"name": name, "src": rtsp_url},
                timeout=timeout,
            )
            return r.status_code in (200, 201, 204)
        except requests.RequestException:
            return False

    def remove_stream(self, name: str, timeout: float = 5.0) -> bool:
        """Xoa stream khoi go2rtc."""
        try:
            r = requests.delete(
                f"{GO2RTC_API}/api/streams",
                params={"name": name},
                timeout=timeout,
            )
            return r.status_code in (200, 204)
        except requests.RequestException:
            return False

    def update_stream(self, name: str, rtsp_url: str) -> bool:
        """Cap nhat URL moi (dung khi stream token het han)."""
        self.remove_stream(name)
        time.sleep(0.2)
        return self.add_stream(name, rtsp_url)

    def get_streams(self, timeout: float = 5.0) -> dict:
        """Lay thong tin tat ca streams dang chay."""
        try:
            r = requests.get(f"{GO2RTC_API}/api/streams", timeout=timeout)
            if r.status_code == 200:
                return r.json() or {}
        except requests.RequestException:
            pass
        return {}

    def stream_info(self, name: str) -> Optional[dict]:
        """Lay thong tin 1 stream cu the."""
        streams = self.get_streams()
        return streams.get(name)

    def has_consumers(self, name: str) -> bool:
        """Kiem tra xem co ai dang xem stream nay khong."""
        info = self.stream_info(name)
        if not info:
            return False
        consumers = info.get("consumers") or []
        return len(consumers) > 0

    # ── URLs ─────────────────────────────────────────────────────────────────
    @staticmethod
    def webrtc_url(name: str) -> str:
        """URL trang WebRTC player built-in cua go2rtc."""
        return f"http://localhost:1984/stream.html?src={name}"

    @staticmethod
    def hls_url(name: str) -> str:
        """URL HLS m3u8 (fallback cho browser khong ho tro WebRTC)."""
        return f"{GO2RTC_API}/api/stream.m3u8?src={name}&mp4"

    @staticmethod
    def mse_url(name: str) -> str:
        """URL MSE mp4 stream."""
        return f"{GO2RTC_API}/api/stream.mp4?src={name}"

    @staticmethod
    def api_base() -> str:
        return GO2RTC_API

    # ── Logs ─────────────────────────────────────────────────────────────────
    def logs(self) -> list[str]:
        return list(self._log_lines[-60:])

    # ── Internal ─────────────────────────────────────────────────────────────
    def _read_output(self):
        proc = self._proc
        if not proc:
            return
        for raw in proc.stdout:
            line = raw.decode("utf-8", errors="replace").rstrip()
            if line:
                self._log_lines.append(line)
                if len(self._log_lines) > 200:
                    self._log_lines = self._log_lines[-200:]
                # Nhan biet go2rtc da san sang khi in dong listen
                if "listen" in line.lower() or "1984" in line:
                    self._started.set()

    def _wait_api(self, timeout: float = 10.0) -> bool:
        """Cho HTTP API san sang bang cach thu GET /api/streams."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                r = requests.get(f"{GO2RTC_API}/api/streams", timeout=1)
                if r.status_code == 200:
                    return True
            except requests.RequestException:
                pass
            time.sleep(0.4)
        return False
