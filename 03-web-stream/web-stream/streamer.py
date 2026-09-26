# -*- coding: utf-8 -*-
"""
HLS Streamer - ffmpeg keo RTSP -> HLS segments (.m3u8 + .ts).
Moi camera stream duoc cap 1 session_id rieng.
Output: runtime/hls/<session_id>/playlist.m3u8
"""
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from collections import deque
from pathlib import Path
from typing import Optional


def find_ffmpeg() -> Optional[str]:
    """Tim ffmpeg trong PATH hoac thu muc ffmpeg_bin ke ben app.py."""
    if shutil.which("ffmpeg"):
        return shutil.which("ffmpeg")
    # Tim trong ffmpeg_bin cung cap voi app
    app_dir = Path(__file__).resolve().parent
    candidates = [
        app_dir / "ffmpeg_bin" / "ffmpeg.exe",
        app_dir / "ffmpeg_bin" / "bin" / "ffmpeg.exe",
        # Thu muc cha (thu muc Python chua cc_client)
        app_dir.parent / "ffmpeg_bin" / "ffmpeg.exe",
        app_dir.parent / "ffmpeg_bin" / "bin" / "ffmpeg.exe",
    ]
    for p in candidates:
        if p.exists():
            return str(p)
    # Quet rong trong ffmpeg_bin cha
    parent_bin = app_dir.parent / "ffmpeg_bin"
    if parent_bin.exists():
        for p in parent_bin.rglob("ffmpeg.exe"):
            return str(p)
    return None


_SID_RE = re.compile(r"^[a-f0-9]{10,32}$")


class HlsStreamer:
    """
    Quan ly 1 tien trinh ffmpeg de tao HLS stream.

    Luong hoat dong:
        start(rtsp_url, sid?) -> sid
        restart(new_url)       -> restart ffmpeg voi URL moi, giu nguyen sid
        stop()
        is_running() -> bool
        logs()       -> list[str]  (50 dong stderr gan nhat)
    """

    def __init__(self, output_root: Path, ffmpeg_path: Optional[str] = None):
        self.output_root = output_root
        self.ffmpeg_path = ffmpeg_path or find_ffmpeg()
        if not self.ffmpeg_path:
            raise RuntimeError(
                "Khong tim thay ffmpeg. "
                "Cai ffmpeg va them vao PATH, hoac dat vao thu muc ffmpeg_bin/."
            )

        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None
        self._sid: Optional[str] = None
        self._current_url: Optional[str] = None
        self._logs: deque = deque(maxlen=120)
        self._stderr_thread: Optional[threading.Thread] = None

    # ── Public API ───────────────────────────────────────────────────────────
    @property
    def sid(self) -> Optional[str]:
        return self._sid

    @property
    def playlist_path(self) -> Optional[Path]:
        if self._sid:
            return self.output_root / self._sid / "playlist.m3u8"
        return None

    def start(self, rtsp_url: str, sid: Optional[str] = None) -> str:
        """
        Bat dau (hoac khoi dong lai) ffmpeg.
        Neu sid duoc truyen va hop le thi giu nguyen session dir.
        Tra ve sid.
        """
        with self._lock:
            # Tao hoac tai su dung sid
            if sid and _SID_RE.match(sid):
                self._sid = sid
            else:
                self._sid = uuid.uuid4().hex[:12]

            self._current_url = rtsp_url
            session_dir = self.output_root / self._sid
            session_dir.mkdir(parents=True, exist_ok=True)

            # Xoa segments cu de tranh playlist cu bi doc
            for f in session_dir.glob("*.ts"):
                try:
                    f.unlink()
                except OSError:
                    pass
            playlist = session_dir / "playlist.m3u8"
            if playlist.exists():
                try:
                    playlist.unlink()
                except OSError:
                    pass

            self._stop_proc()
            self._launch(rtsp_url, session_dir)
            return self._sid

    def restart(self, new_url: str):
        """Khoi dong lai ffmpeg voi URL moi, giu nguyen sid."""
        with self._lock:
            if not self._sid:
                return
            self._current_url = new_url
            session_dir = self.output_root / self._sid
            session_dir.mkdir(parents=True, exist_ok=True)
            self._stop_proc()
            self._launch(new_url, session_dir)

    def stop(self):
        with self._lock:
            self._stop_proc()

    def is_running(self) -> bool:
        with self._lock:
            return self._proc is not None and self._proc.poll() is None

    def logs(self) -> list:
        return list(self._logs)

    # ── Internal ─────────────────────────────────────────────────────────────
    def _launch(self, rtsp_url: str, session_dir: Path):
        playlist = str(session_dir / "playlist.m3u8")
        segment_tmpl = str(session_dir / "seg%05d.ts")

        cmd = [
            self.ffmpeg_path,
            "-loglevel", "warning",
            # RTSP options
            "-rtsp_transport", "tcp",
            "-rw_timeout", "15000000",   # 15s timeout (microseconds)
            "-i", rtsp_url,
            # Video: transcode sang H.264 de browser chay duoc (HLS requirement)
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-tune", "zerolatency",
            "-pix_fmt", "yuv420p",
            # Bo audio (camera thuong khong co, tranh loi)
            "-an",
            # HLS output
            "-f", "hls",
            "-hls_time", "2",
            "-hls_list_size", "6",
            "-hls_flags", "delete_segments+append_list",
            "-hls_segment_filename", segment_tmpl,
            playlist,
        ]

        self._logs.clear()
        self._logs.append(f"[start] {time.strftime('%H:%M:%S')} -> {rtsp_url[:80]}")

        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        self._proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            creationflags=creationflags,
        )

        # Doc stderr background
        t = threading.Thread(target=self._read_stderr, daemon=True)
        t.start()
        self._stderr_thread = t

    def _stop_proc(self):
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

    def _read_stderr(self):
        proc = self._proc
        if not proc:
            return
        for raw in proc.stderr:
            line = raw.decode("utf-8", errors="replace").strip()
            if line:
                self._logs.append(f"[ffmpeg] {line}")

    def wait_playlist(self, timeout: float = 20.0) -> bool:
        """Cho den khi playlist.m3u8 xuat hien (ffmpeg da bat dau ghi)."""
        if not self._sid:
            return False
        playlist = self.output_root / self._sid / "playlist.m3u8"
        deadline = time.time() + timeout
        while time.time() < deadline:
            if playlist.exists() and playlist.stat().st_size > 0:
                return True
            time.sleep(0.5)
        return False
