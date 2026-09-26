# -*- coding: utf-8 -*-
"""
Web-Stream - Flask app voi go2rtc backend.
go2rtc xu ly RTSP -> WebRTC/HLS, Flask lo login + device list.
"""
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    url_for,
    jsonify,
    Response,
)
import requests as _req

from cybercity_client import CyberCityClient
from go2rtc_manager import Go2RtcManager, STREAM_NAME

# ── Flask app ─────────────────────────────────────────────────────────────────
APP_DIR = Path(__file__).resolve().parent
app = Flask(__name__)
app.secret_key = os.environ.get("WEBSTREAM_SECRET", "webstream-dev-secret-2024")

# ── go2rtc manager (singleton) ────────────────────────────────────────────────
go2rtc = Go2RtcManager()

# ── Global state ──────────────────────────────────────────────────────────────
_lock = threading.RLock()

_client: Optional[CyberCityClient] = None
_devices: list = []

_renew_stop: Optional[threading.Event] = None
_renew_thread: Optional[threading.Thread] = None


@dataclass
class ActiveStream:
    device_code: str
    device_name: str
    device_ip: str
    channel: int
    final_url: str
    stream_name: str = STREAM_NAME
    started_at: float = field(default_factory=time.time)


_active: Optional[ActiveStream] = None

# ── Config mac dinh ───────────────────────────────────────────────────────────
DEFAULT_HOST = os.environ.get("CYBER_HOST", "cybercity.example.local")
DEFAULT_USER = os.environ.get("CYBER_USER", "your-username")


# ── Renew stream token ────────────────────────────────────────────────────────
def _stop_renew():
    global _renew_stop, _renew_thread
    if _renew_stop:
        _renew_stop.set()
    _renew_stop = None
    _renew_thread = None


def _start_renew(device_code: str, channel: int, interval: int = 20):
    global _renew_stop, _renew_thread
    _stop_renew()

    stop_ev = threading.Event()
    _renew_stop = stop_ev

    def loop():
        global _active
        while not stop_ev.wait(interval):
            with _lock:
                if _client is None or _active is None:
                    break
                if _active.device_code != device_code:
                    break
                local_client = _client

            try:
                info, err = local_client.start_video(device_code, channels=(channel,))
                if info and not err:
                    with _lock:
                        if _active and _active.device_code == device_code:
                            _active.final_url = info["final_url"]
                    go2rtc.update_stream(STREAM_NAME, info["final_url"])
            except Exception:
                pass

    t = threading.Thread(target=loop, daemon=True)
    t.start()
    _renew_thread = t


def _reset_state():
    global _client, _devices, _active
    _stop_renew()
    try:
        go2rtc.remove_stream(STREAM_NAME)
    except Exception:
        pass
    _client = None
    _devices = []
    _active = None


# ── Routes ────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    with _lock:
        logged_in = _client is not None
    return redirect(url_for("devices") if logged_in else url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    global _client, _devices
    with _lock:
        if _client is not None:
            return redirect(url_for("devices"))

    if request.method == "GET":
        return render_template(
            "login.html",
            default_host=DEFAULT_HOST,
            default_user=DEFAULT_USER,
        )

    host     = request.form.get("host", "").strip()
    user     = request.form.get("user", "").strip()
    password = request.form.get("password", "").strip()
    mac      = request.form.get("mac", "").strip() or "60:E3:2B:C8:E7:04"

    if not host or not user or not password:
        flash("Vui long nhap day du Host, Username va Password.", "error")
        return render_template("login.html",
                               default_host=host or DEFAULT_HOST,
                               default_user=user or DEFAULT_USER)

    new_client = CyberCityClient(host=host, user=user, password=password, mac=mac)
    ok, msg = new_client.login()
    if not ok:
        flash(f"Dang nhap that bai: {msg}", "error")
        return render_template("login.html",
                               default_host=host, default_user=user)

    devs, err = new_client.get_devices()
    if err:
        flash(f"Lay danh sach camera that bai: {err}", "error")
        new_client.logout()
        return render_template("login.html",
                               default_host=host, default_user=user)

    new_client.start_maintenance()

    # Khoi dong go2rtc neu chua chay
    try:
        if not go2rtc.ensure_running():
            flash("Canh bao: go2rtc khong khoi dong duoc. Stream co the khong hoat dong.", "error")
    except FileNotFoundError as e:
        flash(str(e), "error")

    with _lock:
        _reset_state()
        _client = new_client
        _devices = devs

    return redirect(url_for("devices"))


@app.route("/logout", methods=["POST"])
def logout():
    global _client
    with _lock:
        c = _client
    if c:
        try:
            c.logout()
        except Exception:
            pass
    _reset_state()
    # Dung go2rtc khi logout
    go2rtc.stop_process()
    flash("Da dang xuat.", "info")
    return redirect(url_for("login"))


@app.route("/devices")
def devices():
    with _lock:
        if _client is None:
            return redirect(url_for("login"))
        devs   = list(_devices)
        active = _active

    online, offline = CyberCityClient.parse_devices(devs)
    return render_template(
        "devices.html",
        online=online,
        offline=offline,
        active=active,
        dev_code=CyberCityClient.dev_code,
        dev_name=CyberCityClient.dev_name,
        dev_ip=CyberCityClient.dev_ip,
    )


@app.route("/devices/refresh")
def devices_refresh():
    global _devices
    with _lock:
        if _client is None:
            return redirect(url_for("login"))
        local_client = _client

    devs, err = local_client.get_devices()
    if err:
        flash(f"Loi cap nhat danh sach: {err}", "error")
    else:
        with _lock:
            _devices = devs
        flash("Da cap nhat danh sach camera.", "info")

    return redirect(url_for("devices"))


@app.route("/play/<device_code>", methods=["POST"])
def play(device_code: str):
    global _active

    with _lock:
        if _client is None:
            return redirect(url_for("login"))
        local_client = _client
        cur_active   = _active

    # Neu dang phat dung camera nay -> vao thang player
    if cur_active and cur_active.device_code == device_code:
        return redirect(url_for("player"))

    info, err = local_client.start_video(device_code)
    if err or not info:
        flash(f"Khong the bat dau stream: {err}", "error")
        return redirect(url_for("devices"))

    # Tim ten / IP tu cache
    with _lock:
        devs = list(_devices)
    d_name, d_ip = device_code, ""
    for d in devs:
        if CyberCityClient.dev_code(d) == device_code:
            d_name = CyberCityClient.dev_name(d) or device_code
            d_ip   = CyberCityClient.dev_ip(d)
            break

    # Dung renew cu, xoa stream cu
    _stop_renew()
    go2rtc.remove_stream(STREAM_NAME)
    time.sleep(0.3)

    # Them stream moi vao go2rtc
    ok = go2rtc.add_stream(STREAM_NAME, info["final_url"])
    if not ok:
        flash("go2rtc khong nhan duoc stream. Kiem tra log.", "error")
        return redirect(url_for("devices"))

    with _lock:
        _active = ActiveStream(
            device_code=device_code,
            device_name=d_name,
            device_ip=d_ip,
            channel=info["channel"],
            final_url=info["final_url"],
        )

    _start_renew(device_code, info["channel"], interval=20)
    return redirect(url_for("player"))


@app.route("/stop", methods=["POST"])
def stop_stream():
    global _active
    _stop_renew()
    go2rtc.remove_stream(STREAM_NAME)
    with _lock:
        _active = None
    flash("Da dung stream.", "info")
    return redirect(url_for("devices"))


@app.route("/player")
def player():
    with _lock:
        if _client is None:
            return redirect(url_for("login"))
        active = _active

    if not active:
        flash("Chua chon camera nao.", "info")
        return redirect(url_for("devices"))

    return render_template(
        "player.html",
        active=active,
        go2rtc_api=go2rtc.api_base(),
        stream_name=STREAM_NAME,
    )


@app.route("/status")
def status():
    with _lock:
        active    = _active
        logged_in = _client is not None

    streams = go2rtc.get_streams()
    stream_info = streams.get(STREAM_NAME)

    consumers = 0
    producers = 0
    if stream_info:
        consumers = len(stream_info.get("consumers") or [])
        producers = len(stream_info.get("producers") or [])

    return jsonify({
        "logged_in":    logged_in,
        "go2rtc_ok":    go2rtc.is_running(),
        "streaming":    active is not None,
        "active_device": active.device_name if active else None,
        "consumers":    consumers,
        "producers":    producers,
        "logs":         go2rtc.logs()[-30:],
    })


# ── Proxy WebRTC API cua go2rtc ve Flask port ─────────────────────────────────
# Browser can goi /api/webrtc -> forward toi go2rtc:1984
@app.route("/api/webrtc", methods=["POST", "OPTIONS"])
def proxy_webrtc():
    if request.method == "OPTIONS":
        resp = Response("", status=204)
        resp.headers["Access-Control-Allow-Origin"]  = "*"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
        resp.headers["Access-Control-Allow-Methods"] = "POST, OPTIONS"
        return resp

    try:
        params = dict(request.args)
        r = _req.post(
            f"{go2rtc.api_base()}/api/webrtc",
            params=params,
            data=request.get_data(),
            headers={"Content-Type": request.content_type or "application/sdp"},
            timeout=15,
        )
        resp = Response(r.content, status=r.status_code,
                        content_type=r.headers.get("Content-Type", "application/sdp"))
        resp.headers["Access-Control-Allow-Origin"] = "*"
        return resp
    except Exception as e:
        return jsonify({"error": str(e)}), 502


# ── Run ───────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Web-Stream CyberCity")
    ap.add_argument("--host",  default="0.0.0.0")
    ap.add_argument("--port",  type=int, default=5000)
    ap.add_argument("--debug", action="store_true")
    args = ap.parse_args()

    print(f"Web-Stream dang chay tai http://localhost:{args.port}")
    print("go2rtc se tu dong khoi dong khi ban dang nhap.")
    app.run(host=args.host, port=args.port, debug=args.debug, use_reloader=False)
