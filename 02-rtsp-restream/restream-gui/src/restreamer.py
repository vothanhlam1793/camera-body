# -*- coding: utf-8 -*-
"""
CyberCity Client - Lay RTSP stream tu CyberCity va restream ra link RTSP moi.

Mode:
  --mode vlc        Mo VLC truc tiep voi RTSP URL goc, khong restream (default)
  --mode vlc-serve  VLC pull tu CyberCity va restream ra rtsp://0.0.0.0:<port>/<slug>
                    (co cua so xem, truy cap duoc ca localhost lan LAN)
  --mode ffmpeg     ffmpeg pull + restream ra RTSP local
  --mode ffmpeg-vlc ffmpeg gia lap hanh vi VLC (TCP + user-agent + timeout)

Usage:
  py -X utf8 cc_client.py
  py -X utf8 cc_client.py --mode vlc
  py -X utf8 cc_client.py --mode vlc-serve
  py -X utf8 cc_client.py --mode vlc-serve --port 8554 --slug cam
  py -X utf8 cc_client.py --mode ffmpeg
  py -X utf8 cc_client.py --mode ffmpeg-vlc
"""
import hashlib, requests, urllib3, json, sys, os, time, subprocess, threading, argparse
import shutil, socket, signal
from pathlib import Path

urllib3.disable_warnings()

# ── Config ────────────────────────────────────────────────────────────────────
HOST     = os.environ.get("CYBER_HOST", "")
USER     = os.environ.get("CYBER_USER", "")
PASS     = os.environ.get("CYBER_PASS", "")
MAC      = "60:E3:2B:C8:E7:04"
BASE_DIR = Path(__file__).parent
FFMPEG_DIR = BASE_DIR / "ffmpeg_bin"

# ── Helpers ───────────────────────────────────────────────────────────────────
def md5(s: str) -> str:
    return hashlib.md5(s.encode("utf-8")).hexdigest()

def out(s: str):
    sys.stdout.buffer.write((s + "\n").encode("utf-8"))
    sys.stdout.buffer.flush()

def get_mac() -> str:
    """Lay MAC address thuc cua may, fallback ve MAC tu ws6."""
    try:
        r = subprocess.run(["getmac", "/FO", "CSV", "/NH"],
                           capture_output=True, text=True)
        for line in r.stdout.splitlines():
            parts = [p.strip().strip('"') for p in line.split(",")]
            if len(parts) >= 3 and "-" in parts[0] and len(parts[0]) >= 17:
                return parts[0].replace("-", ":").upper()
    except Exception:
        pass
    return MAC

# ── Login ─────────────────────────────────────────────────────────────────────
def do_login(user: str, password: str, mac: str, timeout: float = 10.0):
    """
    Login theo dung format ws6 frame37:
    KHONG co loginType / secretKey / secretVector / deviceSN
    -> server cap token binh thuong
    """
    sess = requests.Session()
    sess.verify = False

    url = f"https://{HOST}/brms/api/v1.0/accounts/authorize"

    # Step 1
    r1 = sess.post(url,
        json={"userName": user, "ipAddress": "", "clientType": "WINPC_V2"},
        timeout=timeout)
    if r1.status_code != 401:
        return None, sess, f"Step1 expected 401, got {r1.status_code}: {r1.text[:200]}"
    j1 = r1.json()
    realm = j1.get("realm", "")
    rk    = j1.get("randomKey", "")
    pubk  = j1.get("publickey", "")

    # MD5 5 buoc (verified chinh xac tu ws6)
    t1  = md5(password)
    t2  = md5(user + t1)
    t3  = md5(t2)
    t4  = md5(user + ":" + realm + ":" + t3)
    sig = md5(t4 + ":" + rk)

    # Step 2 - GIONG HET frame37 ws6
    r2 = sess.post(url, json={
        "mac":         mac,
        "signature":   sig,
        "userName":    user,
        "randomKey":   rk,
        "publicKey":   pubk,
        "encryptType": "MD5",
        "ipAddress":   "",
        "clientType":  "WINPC_V2",
        "userType":    "0",
    }, timeout=timeout)

    j2    = r2.json()
    token = j2.get("token")
    code  = j2.get("code")
    desc  = j2.get("desc", "")

    if token:
        sess.headers["X-Subject-Token"] = token
        return token, t4, sess, None

    # code 2004 = session cu van con
    # Thu dung token cu (neu co trong rtsp_last.json) de logout dung endpoint
    if code == 2004:
        old_token = None
        try:
            with open("rtsp_last.json", encoding="utf-8") as f:
                old_token = json.load(f).get("loginToken")
        except Exception:
            pass

        if old_token:
            try:
                requests.post(
                    f"https://{HOST}/brms/api/v1.0/accounts/unauthorize",
                    headers={"X-Subject-Token": old_token},
                    json={},
                    verify=False, timeout=8,
                )
            except Exception:
                pass

        # Cho server huy session (can nhieu thoi gian hon)
        time.sleep(5)
        r1b = sess.post(url,
            json={"userName": user, "ipAddress": "", "clientType": "WINPC_V2"},
            timeout=timeout)
        if r1b.status_code == 401:
            j1b = r1b.json()
            realm2 = j1b.get("realm",""); rk2 = j1b.get("randomKey",""); pubk2 = j1b.get("publickey","")
            t1b=md5(password); t2b=md5(user+t1b); t3b=md5(t2b)
            t4b=md5(user+":"+realm2+":"+t3b); sig2=md5(t4b+":"+rk2)
            r2b = sess.post(url, json={
                "mac":mac,"signature":sig2,"userName":user,"randomKey":rk2,
                "publicKey":pubk2,"encryptType":"MD5","ipAddress":"",
                "clientType":"WINPC_V2","userType":"0",
            }, timeout=timeout)
            j2b = r2b.json()
            token2 = j2b.get("token")
            if token2:
                sess.headers["X-Subject-Token"] = token2
                return token2, t4b, sess, None

        login_ip = (j2.get("data") or {}).get("loginIP", "?")
        return None, None, sess, (
            f"Session van active tu IP {login_ip}.\n"
            f"  Giai phap: dong CyberCity app roi chay lai,\n"
            f"  hoac cho ~30s de session tu het han."
        )

    return None, None, sess, f"code={code} desc={desc} raw={json.dumps(j2)[:200]}"

# ── Keepalive ─────────────────────────────────────────────────────────────────
def start_keepalive(sess: requests.Session, token_ref: list, interval: int = 22):
    """Goi keepalive moi 22s. token_ref la list 1 phan tu de co the cap nhat token moi."""
    def loop():
        while True:
            time.sleep(interval)
            try:
                sess.put(
                    f"https://{HOST}/brms/api/v1.0/accounts/keepalive",
                    json={"token": token_ref[0], "duration": 30},
                    timeout=8, verify=False,
                )
            except Exception:
                pass
    threading.Thread(target=loop, daemon=True).start()

# ── Update Token ──────────────────────────────────────────────────────────────
def start_update_token(sess: requests.Session, token_ref: list, temp4: str, interval: int = 22 * 60):
    """Cap nhat token moi 22 phut theo tai lieu: POST /brms/api/v1.0/accounts/updateToken.
    signature = md5(temp4 + ':' + token_hien_tai)
    token_ref la list 1 phan tu [token] de co the cap nhat in-place.
    """
    def loop():
        while True:
            time.sleep(interval)
            try:
                cur_token = token_ref[0]
                sig = md5(temp4 + ":" + cur_token)
                r = sess.post(
                    f"https://{HOST}/brms/api/v1.0/accounts/updateToken",
                    json={"signature": sig},
                    timeout=10, verify=False,
                )
                j = r.json()
                new_token = (j.get("data") or {}).get("token")
                if new_token:
                    token_ref[0] = new_token
                    sess.headers["X-Subject-Token"] = new_token
                    out(f"[+] Update token OK: ...{new_token[-8:]}")
                else:
                    out(f"[!] Update token that bai: {j.get('desc','')}")
            except Exception as e:
                out(f"[!] Update token loi: {e}")
    threading.Thread(target=loop, daemon=True).start()

# ── Logout ────────────────────────────────────────────────────────────────────
def do_logout(sess: requests.Session, token: str, user_name: str = ""):
    """Logout dung endpoint da verify: /admin/API/accounts/unauthorize."""
    try:
        payload = {"userName": user_name, "token": token}
        rd = sess.post(
            f"https://{HOST}/admin/API/accounts/unauthorize",
            headers={"X-Subject-Token": token},
            json=payload,
            verify=False, timeout=8,
        )
        out(f"[*] Logout: HTTP {rd.status_code} - {'OK' if rd.status_code in (200, 204) else rd.text[:60]}")
    except Exception as e:
        out(f"[!] Logout loi: {e}")

# ── Device list ───────────────────────────────────────────────────────────────
def get_devices(sess: requests.Session):
    r = sess.post(f"https://{HOST}/brms/api/v1.0/tree/devices", json={
        "deviceCodes": [], "categories": [], "containVirtualDevice": "1",
        "sourceTypes": [], "resourceTypes": [], "filterAreaAuthority": "0",
    }, timeout=15)
    j = r.json()
    if j.get("code") not in (None, 1000, "1000"):
        return [], f"code={j.get('code')} desc={j.get('desc')}"
    devs = (j.get("data") or {}).get("devices") or []
    return devs, None

# ── StartVideo ────────────────────────────────────────────────────────────────
def start_video(sess: requests.Session, device_code: str, channel: int = 1):
    ch_id = f"{device_code}${channel}$0$0"
    r = sess.post(f"https://{HOST}/brms/api/v1.0/MTS/Video/StartVideo", json={
        "data": {
            "streamType":     "1",
            "channelId":      ch_id,
            "dataType":       "2",
            "enableRtsps":    "0",
            "enableMulticast":"0",
            "fakeSdp":        "0",
        }
    }, timeout=15)
    j = r.json()
    code = j.get("code")
    data = j.get("data") or {}
    url  = data.get("url", "")
    tok  = data.get("token", "")
    sess2= data.get("session", "")
    return code, j.get("desc", ""), url, tok, sess2, ch_id

# ── ffmpeg helpers ────────────────────────────────────────────────────────────
def find_ffmpeg() -> str | None:
    if shutil.which("ffmpeg"):
        return shutil.which("ffmpeg")
    for p in [FFMPEG_DIR / "ffmpeg.exe", FFMPEG_DIR / "bin" / "ffmpeg.exe"]:
        if p.exists():
            return str(p)
    for p in FFMPEG_DIR.rglob("ffmpeg.exe"):
        return str(p)
    return None

def find_free_port(start: int = 8554) -> int:
    for port in range(start, start + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return start

VLC_PATHS = [
    str(BASE_DIR / "vlc" / "vlc.exe"),
    r"C:\Program Files\VideoLAN\VLC\vlc.exe",
    r"C:\Program Files (x86)\VideoLAN\VLC\vlc.exe",
]

def find_vlc():
    return next((p for p in VLC_PATHS if os.path.exists(p)), None)

# ── VLC Restreamer (pull + RTSP server + hien cua so xem) ────────────────────
class VlcRestreamer:
    """
    VLC vua pull RTSP tu CyberCity, vua lam RTSP server output.
    Output: rtsp://0.0.0.0:<port>/<slug>  (truy cap ca localhost lan LAN)
    Dong thoi hien cua so VLC de xem truc tiep.
    """
    def __init__(self, vlc_path: str, src_url: str, port: int, slug: str):
        self.vlc     = vlc_path
        self.src_url = src_url
        self.port    = port
        self.slug    = slug
        self.proc: subprocess.Popen | None = None
        self._lock   = threading.Lock()

    @property
    def local_url(self) -> str:
        return f"rtsp://127.0.0.1:{self.port}/{self.slug}"

    @property
    def lan_url(self) -> str:
        """Lay IP LAN dau tien (khong phai loopback)."""
        try:
            hostname = socket.gethostname()
            for ip in socket.gethostbyname_ex(hostname)[2]:
                if not ip.startswith("127."):
                    return f"rtsp://{ip}:{self.port}/{self.slug}"
        except Exception:
            pass
        return self.local_url

    def _build_cmd(self, src: str) -> list[str]:
        sout = f"#rtp{{sdp=rtsp://:{self.port}/{self.slug}}}"
        return [
            self.vlc,
            "--intf", "dummy",        # khong co cua so, chay background
            src,
            "--sout", sout,
            "--sout-keep",
            "--no-sout-rtp-sap",
            "--ttl=1",
            "--network-caching=300",
        ]

    def start(self, src_url: str | None = None):
        with self._lock:
            self._stop_proc()
            url = src_url or self.src_url
            self.src_url = url
            cmd = self._build_cmd(url)
            out(f"[*] [VLC-SERVE] cmd: {' '.join(cmd[:6])} ...")
            self.proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
        out(f"[+] [VLC-SERVE] VLC dang chay background (PID {self.proc.pid})")

    def update_source(self, new_url: str, new_token: str):
        out(f"[*] Renew stream token: ...{new_token[-6:]}, restart VLC...")
        self.start(new_url)

    def _stop_proc(self):
        if self.proc and self.proc.poll() is None:
            pid = self.proc.pid
            try:
                # Kill toan bo process tree (ke ca child process cua VLC --sout)
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(pid)],
                        capture_output=True,
                    )
                else:
                    self.proc.terminate()
                self.proc.wait(timeout=5)
            except Exception:
                try: self.proc.kill()
                except Exception: pass
        self.proc = None

    def stop(self):
        with self._lock:
            self._stop_proc()

    def is_alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def wait_ready(self, timeout: float = 15.0) -> bool:
        """Cho den khi RTSP port mo (VLC da san sang nhan ket noi)."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", self.port), timeout=1):
                    return True
            except OSError:
                time.sleep(0.5)
        return False


class Restreamer:
    """Pull RTSP goc bang ffmpeg, push ra rtsp://localhost:<port>/<slug>."""
    def __init__(self, ffmpeg_path: str, src_url: str, port: int, slug: str, mode: str = "ffmpeg"):
        self.ffmpeg  = ffmpeg_path
        self.src_url = src_url
        self.port    = port
        self.slug    = slug
        self.mode    = mode
        self.proc: subprocess.Popen | None = None
        self._lock   = threading.Lock()

    @property
    def local_url(self) -> str:
        return f"rtsp://127.0.0.1:{self.port}/{self.slug}"

    def _build_cmd(self, src: str) -> list[str]:
        if self.mode == "ffmpeg-vlc":
            # Gia lap hanh vi VLC khi pull, sau do PUSH vao RTSP server local (MediaMTX/go2rtc)
            return [
                self.ffmpeg,
                "-loglevel", "warning",
                "-rtsp_transport", "tcp",
                "-user_agent", "LibVLC/3.0.20 (LIVE555 Streaming Media v2016.11.28)",
                "-i", src,
                "-c", "copy",
                "-f", "rtsp",
                "-rtsp_transport", "tcp",
                self.local_url.replace("localhost", "127.0.0.1"),
            ]
        else:
            # ffmpeg default: pull tu CyberCity va push vao RTSP server local
            return [
                self.ffmpeg,
                "-loglevel", "warning",
                "-rtsp_transport", "tcp",
                "-i", src,
                "-c", "copy",
                "-f", "rtsp",
                "-rtsp_transport", "tcp",
                self.local_url.replace("localhost", "127.0.0.1"),
            ]

    def start(self, src_url: str | None = None):
        with self._lock:
            self._stop_proc()
            url = src_url or self.src_url
            self.src_url = url
            mode_label = self.mode.upper()
            out(f"[*] [{mode_label}] cmd: {' '.join(self._build_cmd(url)[:8])} ...")
            self.proc = subprocess.Popen(
                self._build_cmd(url),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            threading.Thread(target=self._read_err, daemon=True).start()
        out(f"[+] [{mode_label}] ffmpeg dang chay (PID {self.proc.pid})")

    def update_source(self, new_url: str, new_token: str):
        out(f"[*] Renew stream token: ...{new_token[-6:]}, restart ffmpeg...")
        self.start(new_url)

    def _read_err(self):
        if not self.proc:
            return
        for line in self.proc.stderr:
            txt = line.decode("utf-8", errors="replace").strip()
            if txt:
                out(f"  [stderr] {txt}")

    def _stop_proc(self):
        if self.proc and self.proc.poll() is None:
            pid = self.proc.pid
            try:
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(pid)],
                        capture_output=True,
                    )
                else:
                    self.proc.terminate()
                self.proc.wait(timeout=5)
            except Exception:
                try: self.proc.kill()
                except Exception: pass
        self.proc = None

    def stop(self):
        with self._lock:
            self._stop_proc()

    def is_alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def wait_ready(self, timeout: float = 15.0) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", self.port), timeout=1):
                    return True
            except OSError:
                time.sleep(0.5)
        return False

# ── Stream token renewal ───────────────────────────────────────────────────────
def start_stream_renewal(sess: requests.Session, sel_code: str, ch: int,
                         renew_secs: int, on_new_url):
    """Moi renew_secs giay goi lai StartVideo de lay stream token moi, restart ffmpeg."""
    def loop():
        while True:
            time.sleep(renew_secs)
            try:
                sv_code, sv_desc, url_rtsp, tok, sess_id, ch_id = start_video(sess, sel_code, ch)
                if url_rtsp and tok:
                    base = url_rtsp.split("|")[0]
                    sep  = "&" if "?" in base else "?"
                    new_url = f"{base}{sep}token={tok}"
                    on_new_url(new_url, tok)
            except Exception as e:
                out(f"[!] Renew stream token loi: {e}")
    threading.Thread(target=loop, daemon=True).start()

# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    ap = argparse.ArgumentParser(description="CyberCity Client")
    ap.add_argument("--host",     default="")
    ap.add_argument("--user",     default="")
    ap.add_argument("--password", default="")
    ap.add_argument("--mac",      default="")
    ap.add_argument("--port",     type=int, default=8554, help="RTSP local port (default 8554)")
    ap.add_argument("--slug",     default="cam",          help="Stream name (default: cam)")
    ap.add_argument("--no-vlc",   action="store_true",    help="Khong tu mo VLC")
    ap.add_argument("--mode",     choices=["vlc", "vlc-serve", "ffmpeg", "ffmpeg-vlc"], default="vlc",
                    help="vlc: mo VLC truc tiep | vlc-serve: VLC restream ra RTSP moi | ffmpeg | ffmpeg-vlc (default: vlc)")
    ap.add_argument("--direct",   action="store_true",    help="(Legacy) Chi lay URL, mo VLC truc tiep")
    args = ap.parse_args()

    global HOST
    if args.host:     HOST = args.host.strip()
    user     = args.user.strip()     or USER
    password = args.password.strip() or PASS
    mac      = args.mac.strip()      or get_mac()
    port     = find_free_port(args.port)
    slug     = args.slug.strip()     or "cam"

    out("=" * 60)
    out("CyberCity Client")
    out("=" * 60)
    out(f"Host : {HOST}")
    out(f"User : {user}")
    out(f"MAC  : {mac}")
    out("")

    # Logout session cu neu co
    try:
        with open("rtsp_last.json", encoding="utf-8") as f:
            old = json.load(f)
        old_token = old.get("loginToken", "")
        old_user  = old.get("loginUser", "")
        if old_token:
            out("[*] Logout session cu...")
            _sess = requests.Session()
            _sess.verify = False
            do_logout(_sess, old_token, old_user)
    except Exception:
        pass

    # Login
    out("[*] Dang nhap...")
    token, temp4, sess, err = do_login(user, password, mac)
    if not token:
        out(f"[-] Login that bai: {err}")
        out("")
        out("Nguyen nhan co the:")
        out("  - CyberCity app dang mo va dang login (code 2004)")
        out("    -> Dong app roi chay lai script")
        out("  - Sai mat khau")
        out("  - Sai host")
        sys.exit(1)

    out(f"[+] Login OK! Token: {token}")
    out("")

    # Bat keepalive va update token
    token_ref = [token]
    start_keepalive(sess, token_ref)
    start_update_token(sess, token_ref, temp4)

    # Device list
    out("[*] Lay danh sach thiet bi...")
    devs, err = get_devices(sess)
    if err:
        out(f"[-] Loi lay device list: {err}")
        sys.exit(1)

    def dev_code(d): return d.get("code") or d.get("deviceCode") or ""
    def dev_name(d): return d.get("name") or d.get("deviceName") or ""
    def dev_ip(d):   return d.get("deviceIp") or d.get("ip") or ""
    def dev_online(d): return str(d.get("status", "")).lower() in ("1", "online")

    online  = [d for d in devs if dev_online(d)]
    offline = [d for d in devs if not dev_online(d)]

    out(f"Tong: {len(devs)} thiet bi  |  Online: {len(online)}  |  Offline: {len(offline)}")
    out("")

    if offline:
        out("--- OFFLINE ---")
        for d in offline:
            out(f"  {dev_code(d):>10} | {dev_ip(d):<16} | {dev_name(d)}")
        out("")

    if not online:
        out("[-] Khong co thiet bi nao online.")
        sys.exit(0)

    out("--- ONLINE ---")
    for i, d in enumerate(online, 1):
        out(f"  [{i:02d}] {dev_code(d):>10} | {dev_ip(d):<16} | {dev_name(d)}")
    out("")

    # Chon thiet bi
    try:
        choice = input("Chon thiet bi (nhap so, Enter = 1): ").strip()
    except EOFError:
        choice = "1"
    idx = int(choice) if choice.isdigit() else 1
    if not (1 <= idx <= len(online)):
        out("[-] So khong hop le.")
        sys.exit(1)

    sel = online[idx - 1]
    sel_code = dev_code(sel)
    sel_name = dev_name(sel)
    sel_ip   = dev_ip(sel)
    out(f"\n[*] Chon: {sel_code} | {sel_ip} | {sel_name}")

    # StartVideo - thu channel 1 roi 0
    url_rtsp = tok = sess_id = ch_id = ""
    for ch in [1, 0]:
        sv_code, sv_desc, url_rtsp, tok, sess_id, ch_id = start_video(sess, sel_code, ch)
        out(f"    StartVideo ch={ch}: code={sv_code} desc={sv_desc}")
        if url_rtsp:
            break

    if not url_rtsp:
        out("")
        out("[-] Khong lay duoc RTSP URL.")
        out("    co the camera offline hoac tai khoan thieu quyen video.")
        sys.exit(1)

    # Ghep token vao URL
    base = url_rtsp.split("|")[0]
    sep  = "&" if "?" in base else "?"
    final_url = f"{base}{sep}token={tok}"

    out("")
    out("=" * 60)
    out("[+] THANH CONG!")
    out("=" * 60)
    out(f"RTSP goc : {final_url}")
    out("")

    # Luu file
    result = {
        "host":        HOST,
        "deviceCode":  sel_code,
        "deviceName":  sel_name,
        "channelId":   ch_id,
        "rtspUrl":     url_rtsp,
        "streamToken": tok,
        "session":     sess_id,
        "finalUrl":    final_url,
        "loginToken":  token,
        "loginUser":   user,
    }
    with open("rtsp_last.json", "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

    # ── Mode VLC (hoac legacy --direct): chi mo VLC truc tiep voi URL goc ──
    if args.mode == "vlc" or args.direct:
        out(f"Dan vao VLC: {final_url}")
        out("=" * 60)
        vlc = find_vlc()
        if vlc and not args.no_vlc:
            subprocess.Popen([vlc, "--network-caching=300", final_url])
            out("[+] Da mo VLC.")
        elif not vlc:
            out("[!] Khong tim thay VLC. Mo thu cong bang URL tren.")
        out("")
        do_logout(sess, token_ref[0], user)
        return

    # ── Mode VLC-SERVE: VLC pull tu CyberCity va restream ra RTSP moi ──────
    if args.mode == "vlc-serve":
        vlc = find_vlc()
        if not vlc:
            out("[-] Khong tim thay VLC.")
            out("    Cai VLC tai: https://www.videolan.org/vlc/")
            out(f"    Hoac dan URL vao VLC thu cong: {final_url}")
            do_logout(sess, token_ref[0], user)
            sys.exit(1)

        local_rtsp = f"rtsp://localhost:{port}/{slug}"
        out(f"[+] VLC      : {vlc}")
        out(f"[*] Mode     : vlc-serve (pull + RTSP server)")
        out("Nhan Ctrl+C de dung.")
        out("=" * 60)

        restreamer = VlcRestreamer(vlc, final_url, port, slug)
        restreamer.start()

        out("[*] Cho VLC khoi dong va RTSP server san sang...")
        ready = restreamer.wait_ready(timeout=20.0)
        if not ready:
            out("[!] RTSP port chua mo sau 20s - VLC co the can them thoi gian.")
            out("    Thu ket noi sau vai giay.")

        out("")
        out("=" * 60)
        out("[+] RESTREAM DANG CHAY!")
        out("    Dan link vao VLC / AI app / bat ky RTSP player:")
        out(f"    Local : {restreamer.local_url}")
        out(f"    LAN   : {restreamer.lan_url}")
        out("=" * 60)

        def on_exit_vlc(sig, frame):
            out("\n[*] Dang dung...")
            restreamer.stop()
            do_logout(sess, token_ref[0], user)
            out("[*] Da logout. Tam biet.")
            sys.exit(0)

        signal.signal(signal.SIGINT, on_exit_vlc)
        if hasattr(signal, "SIGTERM"):
            signal.signal(signal.SIGTERM, on_exit_vlc)

        # Watchdog: tu dong restart VLC neu bi chet
        while True:
            time.sleep(5)
            if not restreamer.is_alive():
                out("[!] VLC bi dung. Khoi dong lai...")
                restreamer.start()


    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        out("[-] Khong tim thay ffmpeg. Chay lai voi --mode vlc de mo VLC truc tiep.")
        out(f"    Dan URL vao VLC thu cong: {final_url}")
        do_logout(sess, token_ref[0], user)
        sys.exit(1)

    local_rtsp = f"rtsp://localhost:{port}/{slug}"
    out(f"[+] ffmpeg  : {ffmpeg}")
    out(f"[*] Profile : {args.mode}")
    out(f"[*] Push toi: {local_rtsp}")
    out("Nhan Ctrl+C de dung.")
    out("=" * 60)

    restreamer = Restreamer(ffmpeg, final_url, port, slug, mode=args.mode)
    restreamer.start()

    out("[*] Cho ffmpeg khoi dong...")
    time.sleep(2)
    if not restreamer.is_alive():
        out("[!] ffmpeg da thoat som. Kiem tra [stderr] o tren.")
        do_logout(sess, token_ref[0], user)
        sys.exit(1)

    out("")
    out("=" * 60)
    out("[+] RESTREAM DANG CHAY!")
    out(f"    Dan vao VLC hoac AI app:")
    out(f"    {local_rtsp}")
    out("=" * 60)

    # Xu ly Ctrl+C
    def on_exit(sig, frame):
        out("\n[*] Dang dung...")
        restreamer.stop()
        do_logout(sess, token_ref[0], user)
        out("[*] Da logout. Tam biet.")
        sys.exit(0)

    signal.signal(signal.SIGINT, on_exit)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, on_exit)

    # Giu song, tu dong restart ffmpeg neu bi chet
    while True:
        time.sleep(5)
        if not restreamer.is_alive():
            out("[!] ffmpeg bi dung. Khoi dong lai...")
            restreamer.start()

if __name__ == "__main__":
    main()
