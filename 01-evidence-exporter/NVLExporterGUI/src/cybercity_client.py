# -*- coding: utf-8 -*-
"""
CyberCity (Dahua DSS) API Client
=================================
Class-based Python client cho Dahua DSS Platform.

Nguon tham khao:
  - Dahua HTTP API for DSS V8.7
  - Packet capture thuc te tu CC Client (ws6.pcapng / bk_ws6_ssl.log)

URL thuc te (verified qua pcap):
  Auth   : /admin/API/accounts/authorize
  Keepalive: /admin/API/accounts/keepalive   (body: token + duration)
  Logout : /admin/API/accounts/unauthorize   (body: userName + token)
  Cac API khac: /brms/api/v1.x/...

Usage:
    from cybercity_client import CyberCityClient

    client = CyberCityClient("cybercity.example.local")
    client.login("your-username", "your-password")

    devices = client.get_devices()
    sv = client.start_video(devices[0]["code"])
    print(sv["url"])

    client.logout()
"""

import hashlib
import json
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Optional
import requests
import urllib3

urllib3.disable_warnings()


def _safe_console_write(text: str) -> None:
    stream = getattr(sys, "stdout", None)
    if stream is None:
        return
    try:
        stream.write(text)
        stream.flush()
    except Exception:
        pass


# ── Exceptions ────────────────────────────────────────────────────────────────

class CyberCityError(Exception):
    """Base exception"""

class LoginError(CyberCityError):
    """Login that bai"""

class SessionExpiredError(CyberCityError):
    """Token het han"""

class APIError(CyberCityError):
    """API tra ve code != 1000"""
    def __init__(self, code: int, desc: str, data: Any = None):
        super().__init__(f"[{code}] {desc}")
        self.code = code
        self.desc = desc
        self.data = data


# ── Data models ───────────────────────────────────────────────────────────────

@dataclass
class LoginInfo:
    token: str
    user_id: str
    user_name: str
    credential: str          # dung de download anh/file
    duration: int            # keepalive interval (giay)
    token_rate: int          # update token interval (giay)
    user_level: str          # 1=Super Admin, 2=Admin, 3=Custom
    sip_num: str = ""
    poc_id: str = ""


@dataclass
class Device:
    code: str
    name: str
    ip: str
    status: str              # "1" hoac "online" = online
    category: str = ""
    device_type: str = ""
    raw: dict = field(default_factory=dict)

    @property
    def is_online(self) -> bool:
        return str(self.status).lower() in ("1", "online")


@dataclass
class StreamInfo:
    url: str
    token: str
    session: str
    channel_id: str
    code: int
    desc: str


# ── Client ────────────────────────────────────────────────────────────────────

class CyberCityClient:
    """
    Client cho Dahua DSS / CyberCity platform.

    Parameters
    ----------
    host : str
        IP hoac hostname cua server, vi du "cybercity.example.local"
    port : int
        Port HTTPS (mac dinh 443)
    verify_ssl : bool
        Tat SSL verification (mac dinh False vi server dung self-signed cert)
    timeout : float
        Timeout mac dinh cho cac request (giay)
    """

    # URL da xac nhan qua packet capture thuc te
    _AUTH_URL       = "/admin/API/accounts/authorize"
    _KEEPALIVE_URL  = "/admin/API/accounts/keepalive"
    _UNAUTHORIZE_URL= "/admin/API/accounts/unauthorize"

    # URL theo docs DSS v8.7
    _DEVICES_URL    = "/brms/api/v1.0/tree/devices"
    _START_VIDEO_URL= "/brms/api/v1.0/MTS/Video/StartVideo"
    _STOP_VIDEO_URL = "/brms/api/v1.0/MTS/Video/StopVideo"
    _UPDATE_TOKEN_URL= "/brms/api/v1.0/accounts/updateToken"
    _USER_INFO_URL  = "/brms/api/v1.1/account/user"
    _LICENSE_URL    = "/brms/api/v1.1/license"
    _PTZ_URL        = "/brms/api/v1.0/ptz/control"
    _SNAPSHOT_URL   = "/brms/api/v1.0/MTS/Video/Snapshot"
    _ALARM_LIST_URL = "/brms/api/v1.0/alarm/list"
    _DEVICE_DETAIL_URL = "/brms/api/v1.1/device/{deviceCode}"
    _DEVICE_STATUS_URL = "/brms/api/v1.1/device/status/list"

    def __init__(
        self,
        host: str,
        port: int = 443,
        verify_ssl: bool = False,
        timeout: float = 10.0,
    ):
        self.host = host
        self.port = port
        self.verify_ssl = verify_ssl
        self.timeout = timeout

        self._sess = requests.Session()
        self._sess.verify = verify_ssl

        self._login_info: Optional[LoginInfo] = None
        self._keepalive_thread: Optional[threading.Thread] = None
        self._keepalive_stop = threading.Event()

    # ── Internal helpers ──────────────────────────────────────────────────────

    def _url(self, path: str) -> str:
        return f"https://{self.host}:{self.port}{path}"

    @staticmethod
    def _md5(s: str) -> str:
        return hashlib.md5(s.encode("utf-8")).hexdigest()

    def _compute_signature(self, user: str, password: str, realm: str, random_key: str) -> str:
        """MD5 5-buoc theo DSS auth spec"""
        t1  = self._md5(password)
        t2  = self._md5(user + t1)
        t3  = self._md5(t2)
        t4  = self._md5(user + ":" + realm + ":" + t3)
        sig = self._md5(t4 + ":" + random_key)
        return sig

    def _check_code(self, j: dict) -> dict:
        """Kiem tra code == 1000, nem APIError neu khac"""
        code = j.get("code")
        if code is not None and code != 1000:
            raise APIError(code, j.get("desc", ""), j.get("data"))
        return j

    def _post(self, path: str, **kwargs) -> dict:
        r = self._sess.post(self._url(path), timeout=self.timeout, verify=self.verify_ssl, **kwargs)
        r.raise_for_status()
        return r.json()

    def _get(self, path: str, **kwargs) -> dict:
        r = self._sess.get(self._url(path), timeout=self.timeout, verify=self.verify_ssl, **kwargs)
        r.raise_for_status()
        return r.json()

    def _put(self, path: str, **kwargs) -> dict:
        r = self._sess.put(self._url(path), timeout=self.timeout, verify=self.verify_ssl, **kwargs)
        r.raise_for_status()
        return r.json()

    # ── Auth ──────────────────────────────────────────────────────────────────

    def login(
        self,
        user: str,
        password: str,
        mac: str = "",
        login_type: str = "1",
    ) -> LoginInfo:
        """
        Dang nhap vao DSS platform (2-buoc HTTP Digest).

        Parameters
        ----------
        user : str
            Ten dang nhap
        password : str
            Mat khau (plain text, se duoc md5 truoc khi gui)
        mac : str
            MAC address cua client (optional nhung nen dien)
        login_type : str
            "1" = normal, "2" = multi-session / kick session cu

        Returns
        -------
        LoginInfo

        Raises
        ------
        LoginError
            Neu dang nhap that bai
        """
        url = self._AUTH_URL

        # Buoc 1: Trigger auth - lay realm + randomKey
        r1 = self._sess.post(
            self._url(url),
            json={"userName": user, "ipAddress": "", "clientType": "WINPC_V2"},
            timeout=self.timeout,
            verify=self.verify_ssl,
        )
        if r1.status_code != 401:
            raise LoginError(f"Buoc 1 ky vong 401, nhan {r1.status_code}: {r1.text[:200]}")

        j1 = r1.json()
        realm      = j1.get("realm", "")
        random_key = j1.get("randomKey", "")
        public_key = j1.get("publickey", "")
        sig = self._compute_signature(user, password, realm, random_key)

        # Buoc 2: Gui signature
        r2 = self._sess.post(
            self._url(url),
            json={
                "mac":         mac,
                "signature":   sig,
                "userName":    user,
                "randomKey":   random_key,
                "publicKey":   public_key,
                "encryptType": "MD5",
                "ipAddress":   "",
                "clientType":  "WINPC_V2",
                "userType":    "0",
                "loginType":   login_type,
            },
            timeout=self.timeout,
            verify=self.verify_ssl,
        )
        j2 = r2.json()
        token = j2.get("token")

        if not token:
            code = j2.get("code")
            desc = j2.get("desc", "")
            raise LoginError(f"Login that bai: code={code} desc={desc}")

        # Luu session token vao header
        self._sess.headers["X-Subject-Token"]  = token
        self._sess.headers["Content-Type"]     = "application/json;charset=UTF-8"
        self._sess.headers["Accept-Language"]  = "vi"

        self._login_info = LoginInfo(
            token      = token,
            user_id    = j2.get("userId", ""),
            user_name  = j2.get("userName", user),
            credential = j2.get("credential", ""),
            duration   = int(j2.get("duration", 30)),
            token_rate = int(j2.get("tokenRate", 1800)),
            user_level = j2.get("userLevel", ""),
            sip_num    = j2.get("sipNum", ""),
            poc_id     = j2.get("pocId", ""),
        )

        return self._login_info

    def login_or_kick(
        self,
        user: str,
        password: str,
        mac: str = "",
    ) -> LoginInfo:
        """
        Dang nhap. Neu bi code 2004 (session cu con song), tu dong kick va login lai.

        Phuong phap:
          1. login(login_type="1")
          2. Neu 2004 → login(login_type="2")  # kick session cu
          3. Neu van that bai → cho 35s roi thu lan cuoi
        """
        try:
            return self.login(user, password, mac, login_type="1")
        except LoginError as e:
            # Kiem tra xem co phai loi 2004 khong
            # (LoginError message chua "code=2004")
            if "2004" not in str(e):
                raise

        # Thu kick session cu bang loginType=2
        try:
            return self.login(user, password, mac, login_type="2")
        except LoginError:
            pass

        # Cho session cu het han (30s) roi thu lan cuoi
        for i in range(35, 0, -5):
            _safe_console_write(f"\r[*] Cho session cu het han: con {i}s...  ")
            time.sleep(5)
        _safe_console_write("\n")

        return self.login(user, password, mac, login_type="1")

    def logout(self) -> bool:
        """
        Dang xuat. Goi POST /admin/API/accounts/unauthorize voi body:
          {"userName": "...", "token": "..."}

        Returns True neu thanh cong (code 1000).
        """
        if not self._login_info:
            return False

        self._stop_keepalive()

        try:
            r = self._sess.post(
                self._url(self._UNAUTHORIZE_URL),
                json={
                    "userName": self._login_info.user_name,
                    "token":    self._login_info.token,
                },
                timeout=self.timeout,
                verify=self.verify_ssl,
            )
            j = r.json()
            success = j.get("code") == 1000
        except Exception:
            success = False

        self._login_info = None
        self._sess.headers.pop("X-Subject-Token", None)
        return success

    def keepalive(self) -> bool:
        """
        Gui mot lan keepalive thu cong.
        Body: {"token": "...", "duration": <duration>}

        Server co the tra token moi trong response.data.token
        """
        if not self._login_info:
            return False
        try:
            j = self._put(
                self._KEEPALIVE_URL,
                json={
                    "token":    self._login_info.token,
                    "duration": self._login_info.duration,
                },
            )
            new_token = (j.get("data") or {}).get("token", "")
            if new_token and new_token != self._login_info.token:
                self._login_info.token = new_token
                self._sess.headers["X-Subject-Token"] = new_token
            return j.get("code") == 1000
        except Exception:
            return False

    def start_keepalive(self, interval: Optional[int] = None) -> None:
        """
        Bat dau thread keepalive tu dong (daemon thread).

        Parameters
        ----------
        interval : int, optional
            So giay giua moi lan ping. Mac dinh = duration tu server (thuong 25s).
        """
        self._stop_keepalive()
        self._keepalive_stop.clear()
        secs = interval or (self._login_info.duration - 5 if self._login_info else 25)

        def _loop():
            while not self._keepalive_stop.wait(timeout=secs):
                self.keepalive()

        self._keepalive_thread = threading.Thread(target=_loop, daemon=True, name="cc-keepalive")
        self._keepalive_thread.start()

    def _stop_keepalive(self) -> None:
        self._keepalive_stop.set()
        if self._keepalive_thread and self._keepalive_thread.is_alive():
            self._keepalive_thread.join(timeout=3)
        self._keepalive_thread = None

    def update_token(self) -> str:
        """
        Goi POST /brms/api/v1.0/accounts/updateToken de lay token moi.
        Tra ve token moi.
        """
        j = self._check_code(self._post(self._UPDATE_TOKEN_URL, json={}))
        new_token = (j.get("data") or {}).get("token", "")
        if new_token:
            self._login_info.token = new_token
            self._sess.headers["X-Subject-Token"] = new_token
        return new_token

    # ── Devices ───────────────────────────────────────────────────────────────

    def get_devices(
        self,
        categories: list = None,
        online_only: bool = False,
    ) -> list[Device]:
        """
        Lay danh sach thiet bi tu server.

        Parameters
        ----------
        categories : list, optional
            Loc theo category (vi du ["1"] = camera). None = lay tat ca.
        online_only : bool
            Chi tra ve thiet bi dang online.

        Returns
        -------
        list[Device]
        """
        body = {
            "deviceCodes":        [],
            "categories":         categories or [],
            "containVirtualDevice": "1",
            "sourceTypes":        [],
            "resourceTypes":      [],
            "filterAreaAuthority": "0",
        }
        j    = self._check_code(self._post(self._DEVICES_URL, json=body))
        devs = (j.get("data") or {}).get("devices") or []

        result = []
        for d in devs:
            dev = Device(
                code     = d.get("code") or d.get("deviceCode") or "",
                name     = d.get("name") or d.get("deviceName") or "",
                ip       = d.get("deviceIp") or d.get("ip") or "",
                status   = str(d.get("status", "")),
                category = str(d.get("category") or d.get("deviceCategory") or ""),
                device_type = str(d.get("deviceType") or ""),
                raw      = d,
            )
            if online_only and not dev.is_online:
                continue
            result.append(dev)

        return result

    def get_device_detail(self, device_code: str) -> dict:
        """
        Lay thong tin chi tiet cua mot thiet bi.
        GET /brms/api/v1.1/device/{deviceCode}
        """
        path = self._DEVICE_DETAIL_URL.format(deviceCode=device_code)
        j    = self._check_code(self._get(path))
        return j.get("data") or {}

    def get_device_status(self, device_codes: list[str]) -> list[dict]:
        """
        Kiem tra trang thai online/offline cua nhieu thiet bi cung luc.
        POST /brms/api/v1.1/device/status/list
        """
        j = self._check_code(self._post(
            self._DEVICE_STATUS_URL,
            json={"deviceCodes": device_codes},
        ))
        return (j.get("data") or {}).get("results") or []

    # ── Video streaming ───────────────────────────────────────────────────────

    def start_video(
        self,
        device_code: str,
        channel: int = 1,
        stream_type: str = "1",
    ) -> StreamInfo:
        """
        Lay RTSP URL de xem camera truc tiep.

        Parameters
        ----------
        device_code : str
            Ma thiet bi (lay tu get_devices)
        channel : int
            So kenh, bat dau tu 1 (thu 0 neu 1 khong co)
        stream_type : str
            "1" = main stream, "2" = sub stream

        Returns
        -------
        StreamInfo
            .url   : RTSP URL goc (chua co token)
            .token : RTSP access token
            Dung:  f"{url}?token={token}"  hoac  f"{url}&token={token}"

        Raises
        ------
        APIError neu server tra loi
        """
        ch_id = f"{device_code}${channel}$0$0"
        j = self._post(
            self._START_VIDEO_URL,
            json={"data": {
                "streamType":     stream_type,
                "channelId":      ch_id,
                "dataType":       "2",
                "enableRtsps":    "0",
                "enableMulticast":"0",
                "fakeSdp":        "0",
            }},
        )
        data = j.get("data") or {}
        sv = StreamInfo(
            url        = data.get("url", ""),
            token      = data.get("token", ""),
            session    = data.get("session", ""),
            channel_id = ch_id,
            code       = j.get("code", -1),
            desc       = j.get("desc", ""),
        )

        # Thu kenh 0 neu kenh 1 khong co URL
        if not sv.url and channel == 1:
            return self.start_video(device_code, channel=0, stream_type=stream_type)

        return sv

    def get_rtsp_url(self, device_code: str, channel: int = 1) -> str:
        """
        Tra ve RTSP URL day du (co token), giu nguyen percent-encoding cua server.

        Server tra URL dang:
          rtsp://host:9100/.../cameraid=1000002%240%26substream=1
        Token ghep bang %26token= (phai giu nguyen encoding, khong dung ? hay &)
        Ket qua:
          rtsp://host:9100/.../cameraid=1000002%240%26substream=1%26token=12345
        """
        sv   = self.start_video(device_code, channel)
        base = sv.url.split("|")[0]          # lay URL dau tien, giu nguyen encoding
        return f"{base}%26token={sv.token}"  # ghep token bang %26

    def stop_video(self, session: str) -> bool:
        """
        Dung stream video (giai phong tai nguyen tren server).
        POST /brms/api/v1.0/MTS/Video/StopVideo
        """
        try:
            j = self._post(self._STOP_VIDEO_URL, json={"data": {"session": session}})
            return j.get("code") == 1000
        except Exception:
            return False

    def snapshot(self, device_code: str, channel: int = 1) -> bytes:
        """
        Chup anh tu camera (tra ve bytes cua anh JPEG).
        POST /brms/api/v1.0/MTS/Video/Snapshot
        """
        ch_id = f"{device_code}${channel}$0$0"
        r = self._sess.post(
            self._url(self._SNAPSHOT_URL),
            json={"data": {"channelId": ch_id}},
            timeout=self.timeout,
            verify=self.verify_ssl,
        )
        r.raise_for_status()
        # Neu server tra JSON thi co the la loi
        if r.headers.get("Content-Type", "").startswith("application/json"):
            j = r.json()
            raise APIError(j.get("code", -1), j.get("desc", "Snapshot that bai"))
        return r.content

    # ── PTZ ──────────────────────────────────────────────────────────────────

    def ptz_control(
        self,
        device_code: str,
        channel: int,
        command: str,
        speed: int = 4,
        action: str = "start",
    ) -> bool:
        """
        Dieu khien PTZ (xoay camera).

        Parameters
        ----------
        command : str
            "left", "right", "up", "down",
            "left_up", "left_down", "right_up", "right_down",
            "zoom_in", "zoom_out", "focus_near", "focus_far",
            "iris_open", "iris_close", "auto_scan", "wiper"
        speed : int
            Toc do (1-8, mac dinh 4)
        action : str
            "start" = bat dau quay, "stop" = dung lai

        Returns True neu thanh cong.
        """
        PTZ_CMD_MAP = {
            "left":        1,  "right":      2,
            "up":          3,  "down":       4,
            "left_up":     5,  "left_down":  6,
            "right_up":    7,  "right_down": 8,
            "zoom_in":     11, "zoom_out":   12,
            "focus_near":  13, "focus_far":  14,
            "iris_open":   15, "iris_close": 16,
            "auto_scan":   21, "wiper":      30,
        }
        cmd_code = PTZ_CMD_MAP.get(command.lower())
        if cmd_code is None:
            raise ValueError(f"PTZ command khong hop le: {command}. Chon: {list(PTZ_CMD_MAP)}")

        ch_id = f"{device_code}${channel}$0$0"
        try:
            j = self._post(
                self._PTZ_URL,
                json={
                    "channelId": ch_id,
                    "command":   cmd_code,
                    "action":    0 if action == "start" else 1,
                    "speed":     speed,
                },
            )
            return j.get("code") == 1000
        except Exception:
            return False

    def ptz_preset(self, device_code: str, channel: int, preset_num: int, action: str = "goto") -> bool:
        """
        PTZ preset: "goto", "set", "delete"
        """
        ACTION_MAP = {"goto": 0, "set": 1, "delete": 2}
        ch_id = f"{device_code}${channel}$0$0"
        try:
            j = self._post(
                "/brms/api/v1.0/ptz/preset",
                json={
                    "channelId":  ch_id,
                    "presetNum":  preset_num,
                    "action":     ACTION_MAP.get(action, 0),
                },
            )
            return j.get("code") == 1000
        except Exception:
            return False

    # ── Alarm ─────────────────────────────────────────────────────────────────

    def get_alarms(
        self,
        page: int = 1,
        page_size: int = 20,
        status: Optional[str] = None,
        device_codes: Optional[list] = None,
    ) -> dict:
        """
        Lay danh sach alarm.

        Parameters
        ----------
        status : str, optional
            "0" = chua xu ly, "1" = dang xu ly, "2" = da xu ly
        device_codes : list, optional
            Loc theo thiet bi

        Returns dict co "total" va "results".
        """
        body: dict = {
            "page":     page,
            "pageSize": page_size,
        }
        if status is not None:
            body["status"] = status
        if device_codes:
            body["deviceCodes"] = device_codes

        j = self._check_code(self._post(self._ALARM_LIST_URL, json=body))
        return j.get("data") or {}

    # ── Account / Info ────────────────────────────────────────────────────────

    def get_user_info(self) -> dict:
        """
        Lay thong tin user dang login.
        GET /brms/api/v1.1/account/user
        """
        j = self._check_code(self._get(self._USER_INFO_URL))
        return j.get("data") or {}

    def get_license(self) -> dict:
        """
        Lay thong tin license cua platform.
        GET /brms/api/v1.1/license
        """
        j = self._check_code(self._get(self._LICENSE_URL))
        return j.get("data") or {}

    # ── Context manager ───────────────────────────────────────────────────────

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.logout()

    # ── Properties ────────────────────────────────────────────────────────────

    @property
    def token(self) -> Optional[str]:
        return self._login_info.token if self._login_info else None

    @property
    def is_logged_in(self) -> bool:
        return self._login_info is not None

    @property
    def login_info(self) -> Optional[LoginInfo]:
        return self._login_info
