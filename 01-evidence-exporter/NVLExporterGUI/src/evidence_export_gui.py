# -*- coding: utf-8 -*-
"""
Evidence Export GUI

User-oriented app:
- Login / Logout session
- Date picker (tkcalendar if available)
- Device selection with checkboxes
- Start / Stop batch export
- Realtime progress and logs
"""

from __future__ import annotations

import configparser
import csv
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from pathlib import Path
from typing import Any

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from cybercity_client import CyberCityClient, LoginError
from export_all_evidence_by_date import (
    DEFAULT_FOLDER_PATTERN,
    local_date_to_utc_range,
    date_range_to_utc,
    create_task,
    fetch_all_pages,
    enrich_rows_with_detail,
    apply_file_type_filter,
    download_one,
    write_metadata_csv,
    write_download_csv,
)

try:
    from tkcalendar import DateEntry  # type: ignore
    HAS_DATE_PICKER = True
except Exception:
    HAS_DATE_PICKER = False


APP_TITLE = "NVL Exporter GUI"
APP_VERSION = "1.0.0"

BG_MAIN  = "#f0f4f8"   # nền chính: xám xanh nhạt
BG_CARD  = "#ffffff"   # nền card: trắng
FG_MAIN  = "#1e293b"   # text chính: xanh đen đậm
FG_MUTED = "#64748b"   # text phụ: xám xanh
ACCENT   = "#2563eb"   # xanh dương đậm (blue-600)
SUCCESS  = "#16a34a"   # xanh lá đậm (green-600)
WARN     = "#d97706"   # cam đậm (amber-600) – dễ đọc hơn trên nền sáng
DANGER   = "#dc2626"   # đỏ đậm (red-600)


def _config_path() -> Path:
    """Trả về đường dẫn file config .ini cạnh .exe (hoặc cạnh script khi dev)."""
    if getattr(sys, "frozen", False):          # đang chạy từ PyInstaller .exe
        base = Path(sys.executable).parent
    else:
        base = Path(__file__).parent
    return base / "nvl_exporter.ini"


def _resource_path(filename: str) -> Path:
    """Trả về đường dẫn tới file resource, hoạt động cả khi dev lẫn PyInstaller."""
    if getattr(sys, "frozen", False):
        # PyInstaller giải nén vào sys._MEIPASS (thư mục tạm)
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    else:
        base = Path(__file__).parent
    return base / filename


class ScrollableCheckFrame(ttk.Frame):
    def __init__(self, master):
        super().__init__(master)
        self.canvas = tk.Canvas(self, highlightthickness=0)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas)

        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)

        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1120x820")
        self._set_icon()

        self.client: CyberCityClient | None = None
        self.logged_in = False
        self.devices: list[tuple[str, str]] = []  # (code, name)
        self.dev_vars: dict[str, tk.BooleanVar] = {}

        self.job_thread: threading.Thread | None = None
        self.stop_event = threading.Event()

        self._build_ui()
        self._load_config()                        # ← khôi phục giá trị đã lưu
        self.protocol("WM_DELETE_WINDOW", self._on_close)  # ← lưu khi đóng

    def _set_icon(self) -> None:
        try:
            img = tk.PhotoImage(file=str(_resource_path("logo.png")))
            self.iconphoto(True, img)
            self._icon_img = img   # giữ reference, tránh bị GC thu
        except Exception:
            pass   # không có file logo → dùng icon mặc định, không crash

    def _build_ui(self) -> None:
        self.configure(bg=BG_MAIN)
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except Exception:
            pass

        # ── Base / global ──────────────────────────────────────────────────
        style.configure(".", background=BG_MAIN, foreground=FG_MAIN,
                        font=("Segoe UI", 10))
        style.configure("TFrame", background=BG_MAIN)
        style.configure("TLabel", background=BG_MAIN, foreground=FG_MAIN)
        style.configure("TCheckbutton", background=BG_CARD, foreground=FG_MAIN)
        style.map("TCheckbutton", background=[("active", BG_CARD)])
        style.configure("TRadiobutton", background=BG_CARD, foreground=FG_MAIN)
        style.map("TRadiobutton", background=[("active", BG_CARD)])
        style.configure("TEntry", fieldbackground="#ffffff", foreground=FG_MAIN,
                        bordercolor="#cbd5e1", lightcolor="#e2e8f0")
        style.configure("TCombobox", fieldbackground="#ffffff", foreground=FG_MAIN)
        style.configure("TSpinbox", fieldbackground="#ffffff", foreground=FG_MAIN)

        # ── Card panels ────────────────────────────────────────────────────
        style.configure("Card.TLabelframe",
                        background=BG_CARD, foreground=FG_MAIN,
                        bordercolor="#cbd5e1", relief="solid", borderwidth=1)
        style.configure("Card.TLabelframe.Label",
                        background=BG_CARD, foreground=ACCENT,
                        font=("Segoe UI", 10, "bold"))
        style.configure("Card.TFrame", background=BG_CARD)
        style.configure("Card.TLabel", background=BG_CARD, foreground=FG_MAIN)
        style.configure("Muted.TLabel", background=BG_CARD, foreground=FG_MUTED)

        # ── Buttons ────────────────────────────────────────────────────────
        style.configure("Accent.TButton", foreground="#ffffff", background=ACCENT,
                        bordercolor=ACCENT, focuscolor=ACCENT)
        style.map("Accent.TButton",
                  background=[("active", "#1d4ed8"), ("disabled", "#93c5fd")],
                  foreground=[("disabled", "#ffffff")])

        style.configure("Success.TButton", foreground="#ffffff", background=SUCCESS,
                        bordercolor=SUCCESS)
        style.map("Success.TButton", background=[("active", "#15803d")])

        style.configure("Warn.TButton", foreground="#ffffff", background=WARN,
                        bordercolor=WARN)
        style.map("Warn.TButton", background=[("active", "#b45309")])

        style.configure("Danger.TButton", foreground="#ffffff", background=DANGER,
                        bordercolor=DANGER)
        style.map("Danger.TButton", background=[("active", "#b91c1c")])

        # ── Progress bar ───────────────────────────────────────────────────
        style.configure("Blue.Horizontal.TProgressbar",
                        troughcolor="#e2e8f0", background=ACCENT,
                        bordercolor="#e2e8f0", lightcolor=ACCENT, darkcolor=ACCENT)

        pad = {"padx": 6, "pady": 4}

        hero = tk.Frame(self, bg=ACCENT, height=58)
        hero.pack(fill="x", padx=10, pady=(10, 6))
        tk.Label(hero, text="NVL Exporter GUI", bg=ACCENT, fg="#ffffff",
                 font=("Segoe UI", 16, "bold")).pack(anchor="w", padx=14, pady=(8, 0))
        tk.Label(hero, text=f"v{APP_VERSION}  –  Download batch evidence by date and device", bg=ACCENT,
                 fg="#bfdbfe", font=("Segoe UI", 10)).pack(anchor="w", padx=14)

        # ----- Connection -----
        conn = ttk.LabelFrame(self, text="Connection", style="Card.TLabelframe")
        conn.pack(fill="x", padx=10, pady=8)

        self.var_host = tk.StringVar(value=os.environ.get("CYBER_HOST", "cybercity.example.local"))
        self.var_port = tk.StringVar(value="443")
        self.var_user = tk.StringVar(value=os.environ.get("CYBER_USER", "your-username"))
        self.var_pass = tk.StringVar(value=os.environ.get("CYBER_PASS", ""))
        # MAC is not validated by the server (not part of signature),
        # so we pass an empty string – works on any machine.
        self.var_mac  = tk.StringVar(value="")

        ttk.Label(conn, text="Host", style="Card.TLabel").grid(row=0, column=0, sticky="w", **pad)
        ttk.Entry(conn, textvariable=self.var_host, width=22).grid(row=0, column=1, sticky="w", **pad)
        ttk.Label(conn, text="Port", style="Card.TLabel").grid(row=0, column=2, sticky="w", **pad)
        ttk.Entry(conn, textvariable=self.var_port, width=8).grid(row=0, column=3, sticky="w", **pad)
        ttk.Label(conn, text="User", style="Card.TLabel").grid(row=0, column=4, sticky="w", **pad)
        ttk.Entry(conn, textvariable=self.var_user, width=20).grid(row=0, column=5, sticky="w", **pad)
        ttk.Label(conn, text="Password", style="Card.TLabel").grid(row=0, column=6, sticky="w", **pad)
        ttk.Entry(conn, textvariable=self.var_pass, show="*", width=18).grid(row=0, column=7, sticky="w", **pad)

        self.btn_login = ttk.Button(conn, text="Login", command=self._login, style="Success.TButton")
        self.btn_login.grid(row=0, column=8, **pad)
        self.btn_logout = ttk.Button(conn, text="Logout", command=self._logout, state="disabled", style="Danger.TButton")
        self.btn_logout.grid(row=0, column=9, **pad)
        self.lbl_session = ttk.Label(conn, text="Session: not logged in", style="Muted.TLabel")
        self.lbl_session.grid(row=1, column=0, columnspan=10, sticky="w", padx=8, pady=(0, 4))

        # ----- Export settings -----
        cfg = ttk.LabelFrame(self, text="Export Settings", style="Card.TLabelframe")
        cfg.pack(fill="x", padx=10, pady=6)

        self.var_mode = tk.StringVar(value="single")
        self.var_tz   = tk.StringVar(value="7")   # fixed UTC+7, not shown in UI
        self.var_workers = tk.StringVar(value="8")
        self.var_file_type = tk.StringVar(value="video")
        self.var_skip_existing = tk.BooleanVar(value=True)
        self.var_no_download = tk.BooleanVar(value=False)
        self.var_out = tk.StringVar(value=os.path.abspath("evidence_export_out"))
        self.var_folder_pattern = tk.StringVar(value=DEFAULT_FOLDER_PATTERN)

        ttk.Radiobutton(cfg, text="Single date", variable=self.var_mode, value="single", command=self._toggle_mode).grid(row=0, column=0, sticky="w", **pad)
        ttk.Radiobutton(cfg, text="Date range", variable=self.var_mode, value="range", command=self._toggle_mode).grid(row=0, column=1, sticky="w", **pad)

        ttk.Label(cfg, text="Date", style="Card.TLabel").grid(row=1, column=0, sticky="w", **pad)
        if HAS_DATE_PICKER:
            self.date_single = DateEntry(cfg, width=12, date_pattern="yyyy-mm-dd")
        else:
            self.date_single = ttk.Entry(cfg, width=14)
            self.date_single.insert(0, "2026-05-04")
        self.date_single.grid(row=1, column=1, sticky="w", **pad)

        ttk.Label(cfg, text="From", style="Card.TLabel").grid(row=1, column=2, sticky="w", **pad)
        if HAS_DATE_PICKER:
            self.date_from = DateEntry(cfg, width=12, date_pattern="yyyy-mm-dd")
        else:
            self.date_from = ttk.Entry(cfg, width=14)
            self.date_from.insert(0, "2026-05-01")
        self.date_from.grid(row=1, column=3, sticky="w", **pad)

        ttk.Label(cfg, text="To", style="Card.TLabel").grid(row=1, column=4, sticky="w", **pad)
        if HAS_DATE_PICKER:
            self.date_to = DateEntry(cfg, width=12, date_pattern="yyyy-mm-dd")
        else:
            self.date_to = ttk.Entry(cfg, width=14)
            self.date_to.insert(0, "2026-05-05")
        self.date_to.grid(row=1, column=5, sticky="w", **pad)

        ttk.Label(cfg, text="Workers", style="Card.TLabel").grid(row=1, column=6, sticky="w", **pad)
        ttk.Entry(cfg, textvariable=self.var_workers, width=6).grid(row=1, column=7, sticky="w", **pad)

        ttk.Label(cfg, text="File type", style="Card.TLabel").grid(row=2, column=0, sticky="w", **pad)
        ttk.Combobox(cfg, textvariable=self.var_file_type, values=["video", "audio", "image", "all"], state="readonly", width=10).grid(row=2, column=1, sticky="w", **pad)
        ttk.Checkbutton(cfg, text="Skip existing", variable=self.var_skip_existing).grid(row=2, column=2, sticky="w", **pad)
        ttk.Checkbutton(cfg, text="Metadata only (no download)", variable=self.var_no_download).grid(row=2, column=3, sticky="w", **pad)

        ttk.Label(cfg, text="Output folder", style="Card.TLabel").grid(row=2, column=4, sticky="w", **pad)
        ttk.Entry(cfg, textvariable=self.var_out, width=42).grid(row=2, column=5, columnspan=4, sticky="we", **pad)
        ttk.Button(cfg, text="Browse", command=self._pick_out).grid(row=2, column=9, sticky="w", **pad)

        ttk.Label(cfg, text="Folder pattern", style="Card.TLabel").grid(row=3, column=0, sticky="w", **pad)
        ttk.Entry(cfg, textvariable=self.var_folder_pattern, width=62).grid(row=3, column=1, columnspan=6, sticky="we", **pad)
        ttk.Label(cfg, text="Vars: {date} {yyyy} {mm} {dd} {hour} {device_code} {device_name} {device} {file_name} {file_type}", style="Muted.TLabel").grid(row=3, column=7, columnspan=3, sticky="w", padx=6, pady=4)

        # ----- Bottom row: Devices (left) + Logs+Actions (right) -----
        bottom = ttk.Frame(self)
        bottom.pack(fill="both", expand=True, padx=10, pady=6)
        bottom.columnconfigure(0, weight=1)
        bottom.columnconfigure(1, weight=2)
        bottom.rowconfigure(0, weight=1)

        # ── Devices (left col) ──
        dev = ttk.LabelFrame(bottom, text="Devices", style="Card.TLabelframe")
        dev.grid(row=0, column=0, sticky="nsew", padx=(0, 4))

        bar = ttk.Frame(dev)
        bar.pack(fill="x", padx=4, pady=4)
        self.btn_load_devices = ttk.Button(bar, text="Load Devices", command=self._load_devices, state="disabled", style="Accent.TButton")
        self.btn_load_devices.pack(side="left", padx=4)
        ttk.Button(bar, text="Select All", command=self._select_all_devices, style="Accent.TButton").pack(side="left", padx=4)
        ttk.Button(bar, text="Clear", command=self._clear_devices, style="Warn.TButton").pack(side="left", padx=4)
        self.lbl_dev = ttk.Label(bar, text="0 selected", style="Muted.TLabel")
        self.lbl_dev.pack(side="left", padx=10)

        self.dev_frame = ScrollableCheckFrame(dev)
        self.dev_frame.pack(fill="both", expand=True, padx=4, pady=4)

        # ── Logs + Actions (right col) ──
        lf = ttk.LabelFrame(bottom, text="Logs", style="Card.TLabelframe")
        lf.grid(row=0, column=1, sticky="nsew", padx=(4, 0))
        lf.rowconfigure(1, weight=1)
        lf.columnconfigure(0, weight=1)

        # Action bar nằm trên log text
        act = tk.Frame(lf, bg=BG_CARD, pady=6)
        act.grid(row=0, column=0, sticky="ew", padx=6)

        style_big = ttk.Style()
        style_big.configure("Big.Success.TButton",
                            foreground="#ffffff", background=SUCCESS,
                            font=("Segoe UI", 11, "bold"), padding=(16, 6))
        style_big.map("Big.Success.TButton", background=[("active", "#15803d"), ("disabled", "#bbf7d0")])
        style_big.configure("Big.Danger.TButton",
                            foreground="#ffffff", background=DANGER,
                            font=("Segoe UI", 11, "bold"), padding=(16, 6))
        style_big.map("Big.Danger.TButton", background=[("active", "#b91c1c"), ("disabled", "#fecaca")])

        self.btn_start = ttk.Button(act, text="▶  Start Export", command=self._start,
                                    state="disabled", style="Big.Success.TButton")
        self.btn_start.pack(side="left", padx=(0, 6))

        self.btn_stop = ttk.Button(act, text="⏹  Stop", command=self._stop,
                                   state="disabled", style="Big.Danger.TButton")
        self.btn_stop.pack(side="left", padx=(0, 12))

        # Separator dọc
        ttk.Separator(act, orient="vertical").pack(side="left", fill="y", padx=(0, 12))

        # Progress bar + label
        pb_frame = tk.Frame(act, bg=BG_CARD)
        pb_frame.pack(side="left", fill="x", expand=True)
        self.lbl_prog = ttk.Label(pb_frame, text="Ready", style="Muted.TLabel")
        self.lbl_prog.pack(anchor="w")
        self.pb = ttk.Progressbar(pb_frame, mode="determinate", maximum=100,
                                  style="Blue.Horizontal.TProgressbar")
        self.pb.pack(fill="x", pady=(2, 0))
        self.lbl_active = ttk.Label(pb_frame, text="Active: idle", style="Muted.TLabel")
        self.lbl_active.pack(anchor="w", pady=(2, 0))

        # Separator ngang giữa action bar và worker/log
        ttk.Separator(lf, orient="horizontal").grid(row=1, column=0, sticky="ew", pady=0)

        # Worker monitor
        workers_box = ttk.LabelFrame(lf, text="Active Workers", style="Card.TLabelframe")
        workers_box.grid(row=2, column=0, sticky="nsew", padx=4, pady=(4, 2))
        workers_box.rowconfigure(0, weight=1)
        workers_box.columnconfigure(0, weight=1)

        self.tree_workers = ttk.Treeview(
            workers_box,
            columns=("file", "progress", "bytes"),
            show="headings",
            height=6,
        )
        self.tree_workers.heading("file", text="File")
        self.tree_workers.heading("progress", text="Progress")
        self.tree_workers.heading("bytes", text="Downloaded")
        self.tree_workers.column("file", width=420, anchor="w")
        self.tree_workers.column("progress", width=100, anchor="center")
        self.tree_workers.column("bytes", width=140, anchor="e")
        sbw = ttk.Scrollbar(workers_box, orient="vertical", command=self.tree_workers.yview)
        self.tree_workers.configure(yscrollcommand=sbw.set)
        self.tree_workers.grid(row=0, column=0, sticky="nsew")
        sbw.grid(row=0, column=1, sticky="ns")

        # Log text box
        log_inner = ttk.Frame(lf, style="Card.TFrame")
        log_inner.grid(row=3, column=0, sticky="nsew", padx=4, pady=(2, 4))
        log_inner.rowconfigure(0, weight=1)
        log_inner.columnconfigure(0, weight=1)
        lf.rowconfigure(3, weight=1)

        self.txt = tk.Text(
            log_inner, wrap="word",
            bg="#f8fafc", fg=FG_MAIN,
            insertbackground=FG_MAIN,
            selectbackground="#bfdbfe", selectforeground=FG_MAIN,
            font=("Consolas", 9),
            relief="flat", borderwidth=0,
        )
        _sb = ttk.Scrollbar(log_inner, orient="vertical", command=self.txt.yview)
        self.txt.configure(yscrollcommand=_sb.set)
        _sb.grid(row=0, column=1, sticky="ns")
        self.txt.grid(row=0, column=0, sticky="nsew")

        self._toggle_mode()

    # ---------------- config persistence ----------------
    def _load_config(self) -> None:
        cfg = configparser.ConfigParser()
        p = _config_path()
        if not p.exists():
            return
        try:
            cfg.read(p, encoding="utf-8")
            s = cfg["settings"] if "settings" in cfg else {}
            if s.get("host"):       self.var_host.set(s["host"])
            if s.get("port"):       self.var_port.set(s["port"])
            if s.get("user"):       self.var_user.set(s["user"])
            if s.get("password"):   self.var_pass.set(s["password"])
            if s.get("out"):        self.var_out.set(s["out"])
            if s.get("file_type"):  self.var_file_type.set(s["file_type"])
            if s.get("workers"):    self.var_workers.set(s["workers"])
            if s.get("folder_pattern"):
                self.var_folder_pattern.set(s["folder_pattern"])
            if s.get("skip_existing"):
                self.var_skip_existing.set(s["skip_existing"].lower() == "true")
            if s.get("no_download"):
                self.var_no_download.set(s["no_download"].lower() == "true")
        except Exception:
            pass  # file hỏng → bỏ qua, không crash app

    def _save_config(self) -> None:
        cfg = configparser.ConfigParser()
        cfg["settings"] = {
            "host":          self.var_host.get().strip(),
            "port":          self.var_port.get().strip(),
            "user":          self.var_user.get().strip(),
            "password":      self.var_pass.get(),
            "out":           self.var_out.get().strip(),
            "file_type":     self.var_file_type.get(),
            "workers":       self.var_workers.get().strip(),
            "folder_pattern": self.var_folder_pattern.get().strip(),
            "skip_existing": str(self.var_skip_existing.get()),
            "no_download":   str(self.var_no_download.get()),
        }
        try:
            with open(_config_path(), "w", encoding="utf-8") as f:
                cfg.write(f)
        except Exception:
            pass

    def _on_close(self) -> None:
        self._save_config()
        self.destroy()

    # ---------------- UI helpers ----------------
    def _append_log(self, line: str) -> None:
        self.txt.insert("end", line + "\n")
        self.txt.see("end")

    def _set_progress(self, pct: float, text: str | None = None) -> None:
        pct = max(0.0, min(100.0, pct))
        self.pb["value"] = pct
        self.lbl_prog.configure(text=text or f"{pct:.1f}%")
    def _toggle_mode(self) -> None:
        single = self.var_mode.get() == "single"
        self.date_single.configure(state="normal" if single else "disabled")
        self.date_from.configure(state="disabled" if single else "normal")
        self.date_to.configure(state="disabled" if single else "normal")

    def _pick_out(self) -> None:
        p = filedialog.askdirectory(title="Select output folder")
        if p:
            self.var_out.set(p)

    def _get_date_text(self, widget: Any) -> str:
        if HAS_DATE_PICKER:
            return widget.get_date().strftime("%Y-%m-%d")
        return str(widget.get()).strip()

    def _set_controls_running(self, running: bool) -> None:
        self.btn_start.configure(state="disabled" if running else ("normal" if self.logged_in else "disabled"))
        self.btn_stop.configure(state="normal" if running else "disabled")

    # ---------------- session ----------------
    def _login(self) -> None:
        if self.logged_in:
            messagebox.showinfo(APP_TITLE, "Already logged in")
            return

        try:
            host = self.var_host.get().strip()
            port = int(self.var_port.get().strip() or "443")
            user = self.var_user.get().strip()
            pwd = self.var_pass.get().strip()
            mac = self.var_mac.get().strip()
        except Exception:
            messagebox.showerror(APP_TITLE, "Invalid host/port/user")
            return

        self._append_log("[*] Logging in...")

        def worker() -> None:
            try:
                c = CyberCityClient(host, port=port, verify_ssl=False)
                info = c.login_or_kick(user, pwd, mac)
                c.start_keepalive()
                self.client = c
                self.logged_in = True
                self.after(0, lambda: self._on_login_ok(info.user_name, info.token))
            except LoginError as e:
                self.after(0, lambda: self._append_log(f"[!] Login failed: {e}"))
            except Exception as e:
                self.after(0, lambda: self._append_log(f"[!] Login error: {e}"))

        threading.Thread(target=worker, daemon=True).start()

    def _on_login_ok(self, user_name: str, token: str) -> None:
        self._append_log("[+] Login success")
        self.lbl_session.configure(text=f"Session: logged in as {user_name} (token ...{token[-8:]})")
        self.btn_login.configure(state="disabled")
        self.btn_logout.configure(state="normal")
        self.btn_load_devices.configure(state="normal")
        self.btn_start.configure(state="normal")

    def _logout(self) -> None:
        if self.job_thread and self.job_thread.is_alive():
            messagebox.showwarning(APP_TITLE, "Stop current job before logout")
            return
        if not self.client:
            return
        self._append_log("[*] Logging out...")
        try:
            self.client.logout()
        except Exception:
            pass
        self.client = None
        self.logged_in = False
        self.lbl_session.configure(text="Session: not logged in")
        self.btn_login.configure(state="normal")
        self.btn_logout.configure(state="disabled")
        self.btn_load_devices.configure(state="disabled")
        self.btn_start.configure(state="disabled")
        self._append_log("[+] Logged out")

    # ---------------- devices ----------------
    def _load_devices(self) -> None:
        if not self.client or not self.logged_in:
            messagebox.showwarning(APP_TITLE, "Please login first")
            return

        self._append_log("[*] Loading devices...")

        def worker() -> None:
            try:
                devs = self.client.get_devices(categories=None, online_only=False)
                items = [(d.code, d.name) for d in devs if d.code]
                self.after(0, lambda: self._render_devices(items))
            except Exception as e:
                self.after(0, lambda: self._append_log(f"[!] Load devices failed: {e}"))

        threading.Thread(target=worker, daemon=True).start()

    def _render_devices(self, items: list[tuple[str, str]]) -> None:
        self.devices = sorted(items, key=lambda x: x[0])
        for child in self.dev_frame.inner.winfo_children():
            child.destroy()
        self.dev_vars.clear()

        for i, (code, name) in enumerate(self.devices):
            var = tk.BooleanVar(value=False)
            self.dev_vars[code] = var
            cb = ttk.Checkbutton(
                self.dev_frame.inner,
                text=f"{code} | {name}",
                variable=var,
                command=self._update_dev_count,
            )
            cb.grid(row=i, column=0, sticky="w", padx=4, pady=2)

        self._update_dev_count()
        self._append_log(f"[+] Loaded {len(self.devices)} devices")

    def _select_all_devices(self) -> None:
        for v in self.dev_vars.values():
            v.set(True)
        self._update_dev_count()

    def _clear_devices(self) -> None:
        for v in self.dev_vars.values():
            v.set(False)
        self._update_dev_count()

    def _update_dev_count(self) -> None:
        n = sum(1 for v in self.dev_vars.values() if v.get())
        self.lbl_dev.configure(text=f"{n} selected")

    # ---------------- job ----------------
    def _start(self) -> None:
        if self.job_thread and self.job_thread.is_alive():
            messagebox.showwarning(APP_TITLE, "Job is already running")
            return
        if not self.client or not self.logged_in:
            messagebox.showwarning(APP_TITLE, "Please login first")
            return

        try:
            port = int(self.var_port.get().strip() or "443")
            workers = int(self.var_workers.get().strip() or "8")
            tz = int(self.var_tz.get().strip() or "7")
            if workers < 1:
                workers = 1
        except Exception:
            messagebox.showerror(APP_TITLE, "Invalid Port/Workers/TZ")
            return

        host = self.var_host.get().strip()
        out_root = self.var_out.get().strip() or "evidence_export_out"
        file_type = self.var_file_type.get().strip() or "video"
        folder_pattern = self.var_folder_pattern.get().strip() or DEFAULT_FOLDER_PATTERN

        if self.var_mode.get() == "single":
            d = self._get_date_text(self.date_single)
            start_utc, end_utc = local_date_to_utc_range(d, tz)
            out_tag = d
        else:
            d_from = self._get_date_text(self.date_from)
            d_to = self._get_date_text(self.date_to)
            start_utc, end_utc = date_range_to_utc(d_from, d_to, tz)
            out_tag = f"{d_from}_to_{d_to}"

        selected_codes = [code for code, var in self.dev_vars.items() if var.get()]
        if not selected_codes:
            # no tick => all loaded devices
            selected_codes = [c for c, _ in self.devices]

        if not selected_codes:
            messagebox.showwarning(APP_TITLE, "No devices selected")
            return

        self.stop_event.clear()
        self._set_controls_running(True)
        self._append_log("=" * 60)
        self._append_log("[*] Start export job")
        self._append_log(f"Host      : {host}:{port}")
        self._append_log(f"Date UTC  : {start_utc} -> {end_utc}")
        self._append_log(f"Devices   : {len(selected_codes)}")
        self._append_log(f"File type : {file_type}")
        self._append_log(f"Pattern   : {folder_pattern}")

        root_out = Path(out_root) / out_tag
        # Keep run-level CSV outputs grouped by requested date/range, but store
        # downloaded files under a shared files/yyyy-mm-dd/device tree.
        files_out = Path(out_root) / "files"
        root_out.mkdir(parents=True, exist_ok=True)
        files_out.mkdir(parents=True, exist_ok=True)

        args = {
            "host": host,
            "port": port,
            "tz": tz,
            "workers": workers,
            "file_type": file_type,
            "start_utc": start_utc,
            "end_utc": end_utc,
            "device_codes": selected_codes,
            "root_out": root_out,
            "files_out": files_out,
            "folder_pattern": folder_pattern,
            "skip_existing": self.var_skip_existing.get(),
            "no_download": self.var_no_download.get(),
        }

        self.job_thread = threading.Thread(target=self._run_job, args=(args,), daemon=True)
        self.job_thread.start()

    def _stop(self) -> None:
        if not self.job_thread or not self.job_thread.is_alive():
            return
        self._append_log("[*] Stop requested...")
        self.stop_event.set()

    def _run_job(self, args: dict[str, Any]) -> None:
        try:
            assert self.client is not None

            # refresh device map from already loaded list
            device_name_map = {c: n for c, n in self.devices}

            task_id = create_task(
                self.client,
                args["device_codes"],
                args["start_utc"],
                args["end_utc"],
                20,
                args["file_type"],
            )
            self.after(0, lambda: self._append_log(f"  - taskId: {task_id}"))

            rows = fetch_all_pages(self.client, task_id, args["start_utc"], args["end_utc"], 20)
            self.after(0, lambda: self._append_log(f"  - Total rows: {len(rows)}"))

            rows, fixed = enrich_rows_with_detail(self.client, rows, device_name_map)
            self.after(0, lambda: self._append_log(f"  - Detail enriched: {fixed}"))

            before = len(rows)
            rows = apply_file_type_filter(rows, args["file_type"])
            self.after(0, lambda: self._append_log(f"  - After type filter: {len(rows)}/{before}"))

            metadata_csv = args["root_out"] / "metadata.csv"
            write_metadata_csv(metadata_csv, rows)
            self.after(0, lambda: self._append_log(f"[+] Metadata saved: {metadata_csv}"))

            if args["no_download"]:
                self.after(0, lambda: self._finish_ok("Metadata-only mode done"))
                return

            total = len(rows)
            done = ok = skip = fail = cancel = 0
            results: list[dict[str, Any]] = []
            active: dict[str, dict[str, Any]] = {}
            lock = threading.Lock()
            last_logged_done = -1

            def mark_start(key: str, name: str) -> None:
                with lock:
                    active[key] = {"name": name, "downloaded": 0, "total": 0}

            def mark_done(key: str) -> None:
                with lock:
                    active.pop(key, None)

            def update_bytes(key: str, downloaded: int, total: int) -> None:
                with lock:
                    if key in active:
                        active[key]["downloaded"] = downloaded
                        active[key]["total"] = total

            class _ProxyProgress:
                def mark_start(self, key: str, name: str) -> None:
                    mark_start(key, name)

                def mark_done(self, key: str) -> None:
                    mark_done(key)

                def update_bytes(self, key: str, downloaded: int, total: int) -> None:
                    update_bytes(key, downloaded, total)

            proxy = _ProxyProgress()

            ex = ThreadPoolExecutor(max_workers=max(1, args["workers"]))
            futs = [
                ex.submit(
                    download_one,
                    args["host"],
                    args["port"],
                    self.client.token or "",
                    self.client.login_info.credential if self.client.login_info else "",
                    row,
                    args["files_out"],
                    args["skip_existing"],
                    args["tz"],
                    args["folder_pattern"],
                    proxy,
                    self.stop_event,
                )
                for row in rows
            ]
            pending = set(futs)

            last_ui = 0.0
            try:
                while pending:
                    done_set, pending = wait(pending, timeout=0.3, return_when=FIRST_COMPLETED)
                    for fut in done_set:
                        try:
                            r = fut.result()
                        except Exception as e:
                            r = {"status": "FAIL", "message": str(e), "fileName": ""}
                        results.append(r)
                        done += 1
                        st = str(r.get("status") or "FAIL")
                        if st == "SUCCESS":
                            ok += 1
                        elif st == "SKIP":
                            skip += 1
                        elif st == "CANCEL":
                            cancel += 1
                        else:
                            fail += 1

                    now = time.time()
                    if now - last_ui > 0.5:
                        with lock:
                            active_items = list(active.values())
                        pct = (done * 100.0 / total) if total else 100.0
                        worker_rows: list[tuple[str, str, str]] = []
                        if active_items:
                            parts = []
                            for it in active_items[:4]:
                                n = str(it.get("name") or "")
                                dld = int(it.get("downloaded") or 0)
                                ttl = int(it.get("total") or 0)
                                if ttl > 0:
                                    fp = int((dld * 100) / ttl)
                                    parts.append(f"{n} {fp}%")
                                    worker_rows.append((n, f"{fp}%", f"{dld/1024/1024:.2f}/{ttl/1024/1024:.2f} MB"))
                                else:
                                    parts.append(f"{n} ?%")
                                    worker_rows.append((n, "?%", f"{dld/1024/1024:.2f} MB"))
                            show = " | ".join(parts)
                            if len(active_items) > 4:
                                show += f" ...(+{len(active_items)-4})"
                            for it in active_items[4:12]:
                                n = str(it.get("name") or "")
                                dld = int(it.get("downloaded") or 0)
                                ttl = int(it.get("total") or 0)
                                if ttl > 0:
                                    fp = int((dld * 100) / ttl)
                                    worker_rows.append((n, f"{fp}%", f"{dld/1024/1024:.2f}/{ttl/1024/1024:.2f} MB"))
                                else:
                                    worker_rows.append((n, "?%", f"{dld/1024/1024:.2f} MB"))
                        else:
                            show = "idle"
                            worker_rows = []
                        self.after(0, lambda p=pct, d=done, t=total, o=ok, s=skip, f=fail, c=cancel, sh=show:
                                   self._update_progress_line(p, d, t, o, s, f, c, sh, worker_rows))
                        last_ui = now

                    if done != last_logged_done:
                        self.after(0, lambda d=done, t=total, o=ok, s=skip, f=fail, c=cancel:
                                   self._append_log(f"[DL] {d}/{t} OK={o} SKIP={s} FAIL={f} CANCEL={c}"))
                        last_logged_done = done

                    if self.stop_event.is_set():
                        for f in list(pending):
                            f.cancel()
                        ex.shutdown(wait=False, cancel_futures=True)
                        partial_csv = args["root_out"] / "download_result_partial.csv"
                        write_download_csv(partial_csv, results)
                        self.after(0, lambda: self._append_log(f"[+] Partial results: {partial_csv}"))
                        self.after(0, lambda: self._finish_cancel())
                        return
            finally:
                ex.shutdown(wait=True, cancel_futures=False)

            result_csv = args["root_out"] / "download_result.csv"
            write_download_csv(result_csv, results)
            self.after(0, lambda: self._append_log(f"[+] Download results saved: {result_csv}"))
            self.after(0, lambda: self._finish_ok(f"Done. OK={ok}, SKIP={skip}, FAIL={fail}, CANCEL={cancel}"))

        except Exception as e:
            self.after(0, lambda: self._finish_fail(str(e)))

    def _update_progress_line(self, pct: float, done: int, total: int, ok: int, skip: int, fail: int, cancel: int, active_show: str, worker_rows: list[tuple[str, str, str]]) -> None:
        self._set_progress(pct, f"{done}/{total}  ({pct:.1f}%)  OK={ok}  SKIP={skip}  FAIL={fail}")
        self.lbl_active.configure(text=f"Active: {active_show}")
        self._render_workers(worker_rows)

    def _render_workers(self, rows: list[tuple[str, str, str]]) -> None:
        if not hasattr(self, "tree_workers"):
            return
        for iid in self.tree_workers.get_children():
            self.tree_workers.delete(iid)
        for r in rows:
            self.tree_workers.insert("", "end", values=r)

    def _finish_ok(self, msg: str) -> None:
        self._append_log("[+] " + msg)
        self._set_controls_running(False)
        self.lbl_active.configure(text="Active: idle")
        self._render_workers([])
        if not self.stop_event.is_set():
            self._set_progress(100.0, "Done — " + msg)

    def _finish_cancel(self) -> None:
        self._append_log("[!] Cancelled by user")
        self._set_controls_running(False)
        self.lbl_active.configure(text="Active: cancelled")
        self._render_workers([])
        self._set_progress(self.pb["value"], "Stopped")

    def _finish_fail(self, msg: str) -> None:
        self._append_log("[!] Failed: " + msg)
        self._set_controls_running(False)
        self.lbl_active.configure(text="Active: failed")
        self._render_workers([])
        self._set_progress(self.pb["value"], f"Error: {msg[:60]}")


if __name__ == "__main__":
    app = App()
    app.mainloop()
