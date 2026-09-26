#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import queue
import socket
import subprocess
import threading
import time
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

import cc_client as core


class RestreamGUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Restream Control Center")
        self.geometry("1120x760")
        self.minsize(1000, 700)

        self.log_queue = queue.Queue()
        self.logged_in = False
        self.is_streaming = False
        self.sess = None
        self.token_ref = [""]
        self.login_user = ""
        self.online_devices = []
        self.filtered_devices = []
        self.restreamer = None
        self.stream_started_at = None

        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.after(120, self._drain_log_queue)
        self.after(1000, self._tick_uptime)
        self.after(2000, self._watchdog_stream)

    def _build_ui(self):
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        self.rowconfigure(3, weight=1)

        self.host_var = tk.StringVar(value="")
        self.user_var = tk.StringVar(value="")
        self.pass_var = tk.StringVar(value="")
        self.mode_var = tk.StringVar(value="vlc-serve")
        self.port_var = tk.StringVar(value="8554")
        self.slug_var = tk.StringVar(value="cam")
        self.search_var = tk.StringVar(value="")
        self.online_only_var = tk.BooleanVar(value=True)
        self.status_var = tk.StringVar(value="Disconnected")
        self.uptime_var = tk.StringVar(value="00:00:00")
        self.local_url_var = tk.StringVar(value="-")
        self.lan_url_var = tk.StringVar(value="-")

        step1 = ttk.LabelFrame(self, text="Step 1 - Connection", padding=10)
        step1.grid(row=0, column=0, sticky="ew", padx=12, pady=(12, 8))
        for i in range(8):
            step1.columnconfigure(i, weight=0)
        step1.columnconfigure(7, weight=1)

        ttk.Label(step1, text="Host").grid(row=0, column=0, sticky="w", padx=4, pady=4)
        ttk.Entry(step1, textvariable=self.host_var, width=18).grid(row=0, column=1, sticky="w", padx=4, pady=4)
        ttk.Label(step1, text="User").grid(row=0, column=2, sticky="w", padx=4, pady=4)
        ttk.Entry(step1, textvariable=self.user_var, width=14).grid(row=0, column=3, sticky="w", padx=4, pady=4)
        ttk.Label(step1, text="Password").grid(row=0, column=4, sticky="w", padx=4, pady=4)
        ttk.Entry(step1, textvariable=self.pass_var, show="*", width=14).grid(row=0, column=5, sticky="w", padx=4, pady=4)

        ttk.Button(step1, text="Login", command=self.login, width=12).grid(row=0, column=6, padx=4)
        ttk.Button(step1, text="Logout", command=self.logout, width=12).grid(row=0, column=7, sticky="w", padx=4)

        ttk.Label(step1, text="State:").grid(row=1, column=0, sticky="w", padx=4)
        self.state_badge = ttk.Label(step1, textvariable=self.status_var)
        self.state_badge.grid(row=1, column=1, sticky="w", padx=4)
        ttk.Label(step1, text="Uptime:").grid(row=1, column=2, sticky="w", padx=4)
        ttk.Label(step1, textvariable=self.uptime_var).grid(row=1, column=3, sticky="w", padx=4)

        settings = ttk.LabelFrame(self, text="Restream Settings", padding=10)
        settings.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 8))

        ttk.Label(settings, text="Mode").grid(row=0, column=0, sticky="w", padx=4, pady=4)
        mode_cmb = ttk.Combobox(settings, textvariable=self.mode_var, state="readonly", width=16)
        mode_cmb["values"] = ("vlc-serve", "ffmpeg", "ffmpeg-vlc", "vlc")
        mode_cmb.grid(row=0, column=1, sticky="w", padx=4, pady=4)

        ttk.Label(settings, text="Port").grid(row=0, column=2, sticky="w", padx=4, pady=4)
        ttk.Entry(settings, textvariable=self.port_var, width=10).grid(row=0, column=3, sticky="w", padx=4, pady=4)

        ttk.Label(settings, text="Slug").grid(row=0, column=4, sticky="w", padx=4, pady=4)
        ttk.Entry(settings, textvariable=self.slug_var, width=16).grid(row=0, column=5, sticky="w", padx=4, pady=4)

        ttk.Button(settings, text="Start Restream", command=self.start_restream, width=16).grid(row=0, column=6, padx=8)
        ttk.Button(settings, text="Stop", command=self.stop_restream, width=12).grid(row=0, column=7, padx=4)

        cam_frame = ttk.LabelFrame(self, text="Step 2 - Camera Selection", padding=10)
        cam_frame.grid(row=2, column=0, sticky="nsew", padx=12, pady=(0, 8))
        cam_frame.columnconfigure(0, weight=1)
        cam_frame.rowconfigure(1, weight=1)

        toolbar = ttk.Frame(cam_frame)
        toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        toolbar.columnconfigure(6, weight=1)
        ttk.Button(toolbar, text="Load Cameras", command=self.load_cameras).grid(row=0, column=0, padx=4)
        ttk.Label(toolbar, text="Search").grid(row=0, column=1, padx=(12, 4))
        search_entry = ttk.Entry(toolbar, textvariable=self.search_var, width=28)
        search_entry.grid(row=0, column=2, padx=4)
        search_entry.bind("<KeyRelease>", lambda _e: self.apply_camera_filter())
        ttk.Checkbutton(toolbar, text="Online only", variable=self.online_only_var, command=self.apply_camera_filter).grid(
            row=0, column=3, padx=8
        )
        ttk.Button(toolbar, text="Clear", command=self.clear_search, width=8).grid(row=0, column=4, padx=4)

        columns = ("idx", "code", "ip", "name", "status")
        self.tree = ttk.Treeview(cam_frame, columns=columns, show="headings")
        self.tree.grid(row=1, column=0, sticky="nsew")
        self.tree.heading("idx", text="#")
        self.tree.heading("code", text="Code")
        self.tree.heading("ip", text="IP")
        self.tree.heading("name", text="Name")
        self.tree.heading("status", text="Status")
        self.tree.column("idx", width=50, anchor="center")
        self.tree.column("code", width=120, anchor="center")
        self.tree.column("ip", width=140, anchor="center")
        self.tree.column("name", width=470)
        self.tree.column("status", width=120, anchor="center")

        ys = ttk.Scrollbar(cam_frame, orient="vertical", command=self.tree.yview)
        ys.grid(row=1, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=ys.set)

        bottom = ttk.Frame(self)
        bottom.grid(row=3, column=0, sticky="nsew", padx=12, pady=(0, 12))
        bottom.columnconfigure(0, weight=1)
        bottom.columnconfigure(1, weight=1)
        bottom.rowconfigure(1, weight=1)

        out_box = ttk.LabelFrame(bottom, text="Step 3 - RTSP Output", padding=10)
        out_box.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        out_box.columnconfigure(1, weight=1)
        ttk.Label(out_box, text="LAN").grid(row=0, column=0, sticky="w", padx=4, pady=4)
        ttk.Entry(out_box, textvariable=self.lan_url_var, state="readonly").grid(row=0, column=1, sticky="ew", padx=4, pady=4)
        ttk.Button(out_box, text="Copy", command=lambda: self.copy_text(self.lan_url_var.get()), width=8).grid(row=0, column=2, padx=4)
        ttk.Label(out_box, text="Source").grid(row=1, column=0, sticky="w", padx=4, pady=4)
        ttk.Entry(out_box, textvariable=self.local_url_var, state="readonly").grid(row=1, column=1, sticky="ew", padx=4, pady=4)
        ttk.Button(out_box, text="Copy", command=lambda: self.copy_text(self.local_url_var.get()), width=8).grid(row=1, column=2, padx=4)

        log_box = ttk.LabelFrame(bottom, text="Runtime Logs", padding=10)
        log_box.grid(row=0, column=1, rowspan=2, sticky="nsew", padx=(6, 0))
        log_box.columnconfigure(0, weight=1)
        log_box.rowconfigure(1, weight=1)
        log_toolbar = ttk.Frame(log_box)
        log_toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ttk.Button(log_toolbar, text="Clear", command=self.clear_logs, width=8).pack(side="left", padx=3)
        ttk.Button(log_toolbar, text="Save", command=self.save_logs, width=8).pack(side="left", padx=3)

        self.log_text = tk.Text(log_box, wrap="word", height=14)
        self.log_text.grid(row=1, column=0, sticky="nsew")
        self.log_text.configure(state="disabled")

    def _set_state(self, text):
        self.status_var.set(text)

    def _log(self, level, msg):
        now = datetime.now().strftime("%H:%M:%S")
        self.log_queue.put(f"[{now}] [{level}] {msg}")

    def _safe_int(self, text, default):
        try:
            return int(text)
        except Exception:
            return default

    def _drain_log_queue(self):
        changed = False
        while not self.log_queue.empty():
            changed = True
            line = self.log_queue.get_nowait()
            self.log_text.configure(state="normal")
            self.log_text.insert("end", line + "\n")
            self.log_text.see("end")
            self.log_text.configure(state="disabled")
        if changed:
            self.update_idletasks()
        self.after(120, self._drain_log_queue)

    def _tick_uptime(self):
        if self.is_streaming and self.stream_started_at:
            sec = int(time.time() - self.stream_started_at)
            h = sec // 3600
            m = (sec % 3600) // 60
            s = sec % 60
            self.uptime_var.set(f"{h:02d}:{m:02d}:{s:02d}")
        else:
            self.uptime_var.set("00:00:00")
        self.after(1000, self._tick_uptime)

    def _watchdog_stream(self):
        if self.is_streaming and self.restreamer and not self.restreamer.is_alive():
            self._log("WARN", "Restreamer stopped unexpectedly")
            self.is_streaming = False
            self.restreamer = None
            self.stream_started_at = None
            self._set_state("Error")
        self.after(2000, self._watchdog_stream)

    def clear_logs(self):
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    def save_logs(self):
        path = filedialog.asksaveasfilename(defaultextension=".log", filetypes=[("Log files", "*.log"), ("All files", "*.*")])
        if not path:
            return
        content = self.log_text.get("1.0", "end").strip()
        with open(path, "w", encoding="utf-8") as f:
            f.write(content + "\n")
        self._log("INFO", f"Saved logs: {path}")

    def copy_text(self, text):
        if not text or text == "-":
            return
        self.clipboard_clear()
        self.clipboard_append(text)
        self._log("INFO", f"Copied: {text}")

    def clear_search(self):
        self.search_var.set("")
        self.apply_camera_filter()

    def login(self):
        if self.logged_in:
            self._log("INFO", "Already logged in")
            return

        def worker():
            self._set_state("Connecting")
            core.HOST = self.host_var.get().strip() or core.HOST
            user = self.user_var.get().strip()
            password = self.pass_var.get().strip()
            mac = core.get_mac()
            self._log("INFO", f"Login host={core.HOST}, user={user}, mac={mac}")
            token, temp4, sess, err = core.do_login(user, password, mac)
            if not token:
                self._log("ERROR", f"Login failed: {err}")
                self._set_state("Error")
                return
            self.sess = sess
            self.token_ref = [token]
            self.login_user = user
            self.logged_in = True
            core.start_keepalive(self.sess, self.token_ref)
            core.start_update_token(self.sess, self.token_ref, temp4)
            self._log("INFO", f"Login OK token=...{token[-8:]}")
            self._set_state("Logged in")

        threading.Thread(target=worker, daemon=True).start()

    def logout(self):
        if not self.logged_in or not self.sess:
            self._log("INFO", "Not logged in")
            return
        if self.is_streaming:
            self.stop_restream()
        try:
            core.do_logout(self.sess, self.token_ref[0], self.login_user)
            self._log("INFO", "Logout OK")
        except Exception as e:
            self._log("WARN", f"Logout error: {e}")
        self.logged_in = False
        self.sess = None
        self.token_ref = [""]
        self._set_state("Disconnected")

    def load_cameras(self):
        if not self.logged_in or not self.sess:
            messagebox.showwarning("Not logged in", "Please login first.")
            return

        def worker():
            self._set_state("Loading cameras")
            devs, err = core.get_devices(self.sess)
            if err:
                self._log("ERROR", f"Load cameras failed: {err}")
                self._set_state("Error")
                return
            def apply_in_ui():
                self.online_devices = devs
                self.apply_camera_filter()
                self._log("INFO", f"Loaded total devices: {len(devs)}")
                self._set_state("Cameras loaded")
            self.after(0, apply_in_ui)

        threading.Thread(target=worker, daemon=True).start()

    def apply_camera_filter(self):
        text = self.search_var.get().strip().lower()
        self.tree.delete(*self.tree.get_children())

        def online(d):
            return str(d.get("status", "")).lower() in ("1", "online")

        filtered = []
        for d in self.online_devices:
            code = (d.get("code") or d.get("deviceCode") or "")
            name = (d.get("name") or d.get("deviceName") or "")
            ip = (d.get("deviceIp") or d.get("ip") or "")
            is_online = online(d)
            if self.online_only_var.get() and not is_online:
                continue
            blob = f"{code} {name} {ip}".lower()
            if text and text not in blob:
                continue
            filtered.append(d)

        self.filtered_devices = filtered
        for i, d in enumerate(filtered, 1):
            code = d.get("code") or d.get("deviceCode") or ""
            name = d.get("name") or d.get("deviceName") or ""
            ip = d.get("deviceIp") or d.get("ip") or ""
            status = "online" if str(d.get("status", "")).lower() in ("1", "online") else "offline"
            self.tree.insert("", "end", values=(i, code, ip, name, status))

    def _selected_camera(self):
        sel = self.tree.selection()
        if not sel:
            return None
        vals = self.tree.item(sel[0], "values")
        return {"code": vals[1], "name": vals[3]}

    def start_restream(self):
        if not self.logged_in or not self.sess:
            messagebox.showwarning("Not logged in", "Please login first.")
            return
        cam = self._selected_camera()
        if not cam:
            messagebox.showwarning("No camera", "Please select a camera first.")
            return
        if self.is_streaming:
            self._log("WARN", "Stream already running")
            return

        port = self._safe_int(self.port_var.get().strip(), 8554)
        if port < 1 or port > 65535:
            messagebox.showwarning("Invalid port", "Port must be 1-65535.")
            return

        self.is_streaming = True
        self._set_state("Starting stream")
        self._log("INFO", f"Start camera {cam['code']} - {cam['name']}")

        def worker():
            code = cam["code"]
            url_rtsp = ""
            tok = ""
            for ch in [1, 0]:
                sv_code, sv_desc, url_rtsp, tok, _sess_id, _ch_id = core.start_video(self.sess, code, ch)
                self._log("INFO", f"StartVideo ch={ch}: code={sv_code} desc={sv_desc}")
                if url_rtsp:
                    break
            if not url_rtsp:
                self._log("ERROR", "Cannot get RTSP URL")
                self._set_state("Error")
                self.is_streaming = False
                return

            base = url_rtsp.split("|")[0]
            sep = "&" if "?" in base else "?"
            final_url = f"{base}{sep}token={tok}"

            mode = self.mode_var.get().strip()
            slug = self.slug_var.get().strip() or "cam"
            try:
                if mode == "vlc":
                    vlc = core.find_vlc()
                    if not vlc:
                        raise RuntimeError("VLC not found")
                    subprocess.Popen([vlc, "--network-caching=300", final_url])
                    self.local_url_var.set(final_url)
                    self.lan_url_var.set("-")
                    self._log("INFO", "Opened direct VLC mode")
                elif mode == "vlc-serve":
                    vlc = core.find_vlc()
                    if not vlc:
                        raise RuntimeError("VLC not found")
                    self.restreamer = core.VlcRestreamer(vlc, final_url, port, slug)
                    self.restreamer.start()
                    time.sleep(1)
                    if not self.restreamer.is_alive():
                        raise RuntimeError("VLC restreamer exited early")
                    self.local_url_var.set(self.restreamer.local_url)
                    self.lan_url_var.set(self.restreamer.lan_url)
                else:
                    ffmpeg = core.find_ffmpeg()
                    if not ffmpeg:
                        raise RuntimeError("ffmpeg not found")
                    self.restreamer = core.Restreamer(ffmpeg, final_url, port, slug, mode=mode)
                    self.restreamer.start()
                    time.sleep(1)
                    if not self.restreamer.is_alive():
                        raise RuntimeError("ffmpeg restreamer exited early")
                    self.local_url_var.set(final_url)
                    self.lan_url_var.set(f"rtsp://{socket.gethostbyname(socket.gethostname())}:{port}/{slug}")
            except Exception as e:
                self._log("ERROR", str(e))
                self._set_state("Error")
                self.is_streaming = False
                return

            self.stream_started_at = time.time()
            self._set_state("Streaming")
            self._log("INFO", f"Source: {self.local_url_var.get()}")
            if self.lan_url_var.get() != "-":
                self._log("INFO", f"Output LAN: {self.lan_url_var.get()}")

        threading.Thread(target=worker, daemon=True).start()

    def stop_restream(self):
        if not self.is_streaming:
            self._log("WARN", "No active stream")
            return
        self._log("INFO", "Stopping restream")
        if self.restreamer:
            try:
                self.restreamer.stop()
                self._log("INFO", "Restreamer stopped")
            except Exception as e:
                self._log("WARN", f"Stop error: {e}")
        self.restreamer = None
        self.is_streaming = False
        self.stream_started_at = None
        self._set_state("Logged in" if self.logged_in else "Disconnected")

    def on_closing(self):
        try:
            if self.is_streaming:
                self.stop_restream()
            if self.logged_in and self.sess:
                core.do_logout(self.sess, self.token_ref[0], self.login_user)
        except Exception:
            pass
        self.destroy()


def main():
    app = RestreamGUI()
    app.mainloop()


if __name__ == "__main__":
    main()
