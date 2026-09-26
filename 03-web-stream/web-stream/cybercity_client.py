# -*- coding: utf-8 -*-
"""
CyberCity API client - tach tu cc_client_vlc_test.py
Quan ly: login, keepalive, update token, device list, start video, logout.
"""
import hashlib
import json
import threading
import time
from typing import Optional

import requests
import urllib3

urllib3.disable_warnings()


def _md5(s: str) -> str:
    return hashlib.md5(s.encode("utf-8")).hexdigest()


class CyberCityClient:
    def __init__(self, host: str, user: str, password: str, mac: str):
        self.host = host
        self.user = user
        self.password = password
        self.mac = mac

        self._sess = requests.Session()
        self._sess.verify = False

        self.token: Optional[str] = None
        self._temp4: Optional[str] = None
        self._token_ref: list = [None]

        self._stop_event = threading.Event()
        self._threads: list[threading.Thread] = []

    # ── Login ────────────────────────────────────────────────────────────────
    def login(self) -> tuple[bool, str]:
        """
        Dang nhap 2 buoc MD5.
        Tra ve (True, "") neu thanh cong, (False, msg) neu loi.
        """
        url = f"https://{self.host}/brms/api/v1.0/accounts/authorize"
        timeout = 12.0

        # Step 1
        try:
            r1 = self._sess.post(
                url,
                json={"userName": self.user, "ipAddress": "", "clientType": "WINPC_V2"},
                timeout=timeout,
            )
        except Exception as e:
            return False, f"Ket noi that bai: {e}"

        if r1.status_code != 401:
            return False, f"Step1: cho 401, nhan {r1.status_code}: {r1.text[:200]}"

        j1 = r1.json()
        realm = j1.get("realm", "")
        rk = j1.get("randomKey", "")
        pubk = j1.get("publickey", "")

        # Tinh signature MD5 5 buoc
        t1 = _md5(self.password)
        t2 = _md5(self.user + t1)
        t3 = _md5(t2)
        t4 = _md5(self.user + ":" + realm + ":" + t3)
        sig = _md5(t4 + ":" + rk)

        # Step 2
        try:
            r2 = self._sess.post(
                url,
                json={
                    "mac": self.mac,
                    "signature": sig,
                    "userName": self.user,
                    "randomKey": rk,
                    "publicKey": pubk,
                    "encryptType": "MD5",
                    "ipAddress": "",
                    "clientType": "WINPC_V2",
                    "userType": "0",
                },
                timeout=timeout,
            )
        except Exception as e:
            return False, f"Step2 loi: {e}"

        j2 = r2.json()
        token = j2.get("token")
        code = j2.get("code")
        desc = j2.get("desc", "")

        if token:
            self.token = token
            self._temp4 = t4
            self._token_ref = [token]
            self._sess.headers["X-Subject-Token"] = token
            return True, ""

        if code == 2004:
            login_ip = (j2.get("data") or {}).get("loginIP", "?")
            return False, (
                f"Session van dang active tu IP {login_ip}. "
                "Hay dong CyberCity app roi thu lai, hoac cho ~30s."
            )

        return False, f"Dang nhap that bai (code={code}, desc={desc})"

    # ── Session maintenance ───────────────────────────────────────────────────
    def start_maintenance(self):
        """Bat dau keepalive (22s) va update token (22 phut) background."""
        self._stop_event.clear()
        self._threads = []

        t1 = threading.Thread(target=self._keepalive_loop, daemon=True)
        t2 = threading.Thread(target=self._update_token_loop, daemon=True)
        t1.start()
        t2.start()
        self._threads = [t1, t2]

    def stop_maintenance(self):
        self._stop_event.set()

    def _keepalive_loop(self):
        while not self._stop_event.wait(22):
            try:
                self._sess.put(
                    f"https://{self.host}/brms/api/v1.0/accounts/keepalive",
                    json={"token": self._token_ref[0], "duration": 30},
                    timeout=8,
                    verify=False,
                )
            except Exception:
                pass

    def _update_token_loop(self):
        while not self._stop_event.wait(22 * 60):
            try:
                cur = self._token_ref[0]
                sig = _md5(self._temp4 + ":" + cur)
                r = self._sess.post(
                    f"https://{self.host}/brms/api/v1.0/accounts/updateToken",
                    json={"signature": sig},
                    timeout=10,
                    verify=False,
                )
                new_token = (r.json().get("data") or {}).get("token")
                if new_token:
                    self._token_ref[0] = new_token
                    self.token = new_token
                    self._sess.headers["X-Subject-Token"] = new_token
            except Exception:
                pass

    # ── Logout ───────────────────────────────────────────────────────────────
    def logout(self):
        self.stop_maintenance()
        try:
            self._sess.post(
                f"https://{self.host}/admin/API/accounts/unauthorize",
                headers={"X-Subject-Token": self._token_ref[0]},
                json={"userName": self.user, "token": self._token_ref[0]},
                verify=False,
                timeout=8,
            )
        except Exception:
            pass

    # ── Devices ──────────────────────────────────────────────────────────────
    def get_devices(self) -> tuple[list, Optional[str]]:
        """Tra ve (danh_sach, None) hoac ([], thong_bao_loi)."""
        try:
            r = self._sess.post(
                f"https://{self.host}/brms/api/v1.0/tree/devices",
                json={
                    "deviceCodes": [],
                    "categories": [],
                    "containVirtualDevice": "1",
                    "sourceTypes": [],
                    "resourceTypes": [],
                    "filterAreaAuthority": "0",
                },
                timeout=15,
            )
            j = r.json()
            if j.get("code") not in (None, 1000, "1000"):
                return [], f"code={j.get('code')} desc={j.get('desc')}"
            devs = (j.get("data") or {}).get("devices") or []
            return devs, None
        except Exception as e:
            return [], str(e)

    # ── Start Video ──────────────────────────────────────────────────────────
    def start_video(
        self, device_code: str, channels: tuple = (1, 0)
    ) -> tuple[Optional[dict], Optional[str]]:
        """
        Goi StartVideo cho device_code, thu lan luot cac channel.
        Tra ve (info_dict, None) hoac (None, msg_loi).
        info_dict: {final_url, stream_token, session, ch_id, channel}
        """
        for ch in channels:
            ch_id = f"{device_code}${ch}$0$0"
            try:
                r = self._sess.post(
                    f"https://{self.host}/brms/api/v1.0/MTS/Video/StartVideo",
                    json={
                        "data": {
                            "streamType": "1",
                            "channelId": ch_id,
                            "dataType": "2",
                            "enableRtsps": "0",
                            "enableMulticast": "0",
                            "fakeSdp": "0",
                        }
                    },
                    timeout=15,
                )
            except Exception as e:
                continue

            j = r.json()
            data = j.get("data") or {}
            url = data.get("url", "")
            tok = data.get("token", "")

            if url and tok:
                base = url.split("|")[0]
                sep = "&" if "?" in base else "?"
                final_url = f"{base}{sep}token={tok}"
                return {
                    "final_url": final_url,
                    "stream_token": tok,
                    "session": data.get("session", ""),
                    "ch_id": ch_id,
                    "channel": ch,
                }, None

        return None, "Khong lay duoc RTSP URL. Camera co the offline hoac thieu quyen."

    # ── Helpers ──────────────────────────────────────────────────────────────
    @staticmethod
    def parse_devices(devs: list) -> tuple[list, list]:
        """Chia danh sach device thanh (online, offline)."""
        def is_online(d):
            return str(d.get("status", "")).lower() in ("1", "online")

        online = [d for d in devs if is_online(d)]
        offline = [d for d in devs if not is_online(d)]
        return online, offline

    @staticmethod
    def dev_code(d: dict) -> str:
        return d.get("code") or d.get("deviceCode") or ""

    @staticmethod
    def dev_name(d: dict) -> str:
        return d.get("name") or d.get("deviceName") or ""

    @staticmethod
    def dev_ip(d: dict) -> str:
        return d.get("deviceIp") or d.get("ip") or ""
