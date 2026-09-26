# -*- coding: utf-8 -*-
"""
Export all evidence by date range.

What this script does:
1) Login to CyberCity
2) Get all device codes
3) Create evidence search task
4) Page through all evidence records
5) Optionally download all files from /dicp-oss/... paths
6) Save metadata and download results to CSV

Examples:
  py -X utf8 export_all_evidence_by_date.py --date 2026-05-04
  py -X utf8 export_all_evidence_by_date.py --from 2026-05-01 --to 2026-05-05
  py -X utf8 export_all_evidence_by_date.py --date 2026-05-04 --no-download
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote
import re
import time
from threading import Lock, Event, Thread
import signal
import subprocess
import shutil

import requests
import urllib3

from cybercity_client import CyberCityClient, LoginError

urllib3.disable_warnings()


DEFAULT_HOST = os.environ.get("CYBER_HOST", "")
DEFAULT_USER = os.environ.get("CYBER_USER", "")
DEFAULT_PASS = os.environ.get("CYBER_PASS", "")
DEFAULT_MAC = "60:E3:2B:C8:E7:04"
DEFAULT_FFPROBE_HINT = r"D:\OneDrive - NVL\Python\ffmpeg_bin\ffmpeg-master-latest-win64-gpl-shared\bin\ffprobe.exe"
DEFAULT_FOLDER_PATTERN = "{yyyy}-{mm}-{dd}/{device_code}_{device_name}"

_FFPROBE_CACHE: str | None = None


def log(msg: str) -> None:
    print(msg, flush=True)


def find_ffprobe() -> str | None:
    global _FFPROBE_CACHE
    if _FFPROBE_CACHE is not None:
        return _FFPROBE_CACHE

    env_path = os.environ.get("FFPROBE_PATH", "").strip()
    candidates: list[Path] = []

    # PyInstaller onefile: binary duoc giai nen vao _MEIPASS
    if getattr(sys, "frozen", False):
        meipass = Path(getattr(sys, "_MEIPASS", ""))
        if meipass:
            candidates.append(meipass / "ffprobe.exe")

    if env_path:
        p = Path(env_path)
        if p.is_dir():
            candidates.append(p / "ffprobe.exe")
        else:
            candidates.append(p)

    candidates.append(Path(DEFAULT_FFPROBE_HINT))

    for c in candidates:
        if c.exists() and c.is_file():
            _FFPROBE_CACHE = str(c)
            return _FFPROBE_CACHE

    which = shutil.which("ffprobe")
    if which:
        _FFPROBE_CACHE = which
        return _FFPROBE_CACHE

    _FFPROBE_CACHE = ""
    return None


def verify_video_playable(path: Path) -> tuple[bool, str]:
    ffprobe = find_ffprobe()
    if not ffprobe:
        return False, "ffprobe_not_found"

    try:
        cmd = [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=nw=1:nk=1",
            str(path),
        ]
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            return False, f"ffprobe_rc_{r.returncode}"

        out = (r.stdout or "").strip().splitlines()
        if not out:
            return False, "ffprobe_no_duration"
        try:
            dur = float(out[0])
        except Exception:
            return False, "ffprobe_bad_duration"
        if dur <= 0:
            return False, "duration_le_zero"
        return True, "ok"
    except Exception as e:
        return False, str(e)


# ---- FFmpeg conversion functions ----

DEFAULT_FFMPEG_HINT = r"D:\OneDrive - NVL\Python\ffmpeg_bin\ffmpeg-master-latest-win64-gpl-shared\bin\ffmpeg.exe"

_FFMPEG_CACHE: str | None = None


def find_ffmpeg() -> str | None:
    global _FFMPEG_CACHE
    if _FFMPEG_CACHE is not None:
        return _FFMPEG_CACHE

    env_path = os.environ.get("FFMPEG_PATH", "").strip()
    candidates: list[Path] = []

    if getattr(sys, "frozen", False):
        meipass = Path(getattr(sys, "_MEIPASS", ""))
        if meipass:
            candidates.append(meipass / "ffmpeg.exe")

    if env_path:
        p = Path(env_path)
        if p.is_dir():
            candidates.append(p / "ffmpeg.exe")
        else:
            candidates.append(p)

    candidates.append(Path(DEFAULT_FFMPEG_HINT))

    for c in candidates:
        if c.exists() and c.is_file():
            _FFMPEG_CACHE = str(c)
            return _FFMPEG_CACHE

    which = shutil.which("ffmpeg")
    if which:
        _FFMPEG_CACHE = which
        return _FFMPEG_CACHE

    _FFMPEG_CACHE = ""
    return None


def convert_to_mp4(src: Path, dst: Path) -> tuple[bool, str]:
    """Convert a video file (e.g., .dav) to .mp4 using ffmpeg."""
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return False, "ffmpeg_not_found"

    # Try copy codec first (fast, no re-encode)
    cmd = [ffmpeg, "-y", "-i", str(src), "-c", "copy", str(dst)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        if r.returncode == 0 and dst.exists() and dst.stat().st_size > 0:
            return True, "ok_copy"
    except Exception:
        pass

    # If copy failed, try re-encode (slower but more compatible)
    cmd2 = [ffmpeg, "-y", "-i", str(src), "-c:v", "libx264", "-c:a", "aac", str(dst)]
    try:
        r2 = subprocess.run(cmd2, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
        if r2.returncode == 0 and dst.exists() and dst.stat().st_size > 0:
            return True, "ok_reencode"
    except Exception as e:
        return False, str(e)

    return False, "ffmpeg_convert_failed"


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Export evidence by date range")
    ap.add_argument("--host", default=DEFAULT_HOST)
    ap.add_argument("--port", type=int, default=443, help="HTTPS port (default: 443)")
    ap.add_argument("--user", default=DEFAULT_USER)
    ap.add_argument("--password", default=DEFAULT_PASS)
    ap.add_argument("--mac", default=DEFAULT_MAC)

    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--date", help="Single local date, format YYYY-MM-DD")
    g.add_argument("--from", dest="date_from", help="Start local date, format YYYY-MM-DD")
    ap.add_argument("--to", dest="date_to", help="End local date, format YYYY-MM-DD")

    ap.add_argument("--tz", type=int, default=7, help="Local timezone offset hours (default: 7)")
    # Server evidence API thuong chi chap nhan toi da 20
    ap.add_argument("--page-size", type=int, default=20)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--out", default="evidence_export_out")
    ap.add_argument(
        "--folder-pattern",
        default=DEFAULT_FOLDER_PATTERN,
        help=(
            "Folder pattern under <out>/files. Available variables: "
            "{date}, {yyyy}, {mm}, {dd}, {hour}, {device_code}, {device_name}, {device}, {file_name}, {file_type}"
        ),
    )
    ap.add_argument("--no-download", action="store_true")
    ap.add_argument("--skip-existing", action="store_true")
    ap.add_argument(
        "--device-codes",
        default="",
        help="Comma-separated device codes to export (default: all devices)",
    )
    ap.add_argument(
        "--file-type",
        choices=["all", "video", "audio", "image"],
        default="video",
        help="Filter evidence type (default: video)",
    )
    return ap.parse_args()


def local_date_to_utc_range(date_str: str, tz_hours: int) -> tuple[str, str]:
    tz = timezone(timedelta(hours=tz_hours))
    d = datetime.strptime(date_str, "%Y-%m-%d")
    start_local = datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=tz)
    end_local = datetime(d.year, d.month, d.day, 23, 59, 59, tzinfo=tz)
    start_utc = start_local.astimezone(timezone.utc)
    end_utc = end_local.astimezone(timezone.utc)
    return (
        start_utc.strftime("%Y%m%dT%H%M%SZ"),
        end_utc.strftime("%Y%m%dT%H%M%SZ"),
    )


def date_range_to_utc(date_from: str, date_to: str, tz_hours: int) -> tuple[str, str]:
    tz = timezone(timedelta(hours=tz_hours))
    d1 = datetime.strptime(date_from, "%Y-%m-%d")
    d2 = datetime.strptime(date_to, "%Y-%m-%d")
    if d2 < d1:
        raise ValueError("--to must be >= --from")
    start_local = datetime(d1.year, d1.month, d1.day, 0, 0, 0, tzinfo=tz)
    end_local = datetime(d2.year, d2.month, d2.day, 23, 59, 59, tzinfo=tz)
    return (
        start_local.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
        end_local.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
    )


def create_task(
    client: CyberCityClient,
    device_codes: list[str],
    start_utc: str,
    end_utc: str,
    page_size: int,
    file_type: str,
) -> str:
    file_type_map = {
        "all": "",
        "video": "1",
        "audio": "2",
        "image": "3",
    }
    payload = {
        "fileType": file_type_map.get(file_type, "1"),
        "marked": "",
        "accessTypes": [1, 2, 3],
        "userGroupId": "",
        "deviceCodes": device_codes,
        "userIds": [],
        "fileName": "",
        "alertCode": "",
        "alertType": "",
        "areaCode": "",
        "fileLabels": [],
        "videoResolution": "",
        "memo": "",
        "startTime": start_utc,
        "endTime": end_utc,
        "queryShareType": "2",
        "oldTaskId": "",
        "pageSize": page_size,
        "page": 1,
        "orderDirection": "1",
    }
    j = client._post("/brms/api/v1.4/evidence/file/page/task", json=payload)
    if j.get("code") != 1000:
        raise RuntimeError(f"Create task failed: {j}")
    task_id = ((j.get("data") or {}).get("taskId") or "").strip()
    if not task_id:
        raise RuntimeError(f"No taskId in response: {j}")
    return task_id


def apply_file_type_filter(rows: list[dict[str, Any]], file_type: str) -> list[dict[str, Any]]:
    if file_type == "all":
        return rows
    wanted = {"video": 1, "audio": 2, "image": 3}[file_type]
    out: list[dict[str, Any]] = []
    for r in rows:
        try:
            t = int(str(r.get("fileType", "0")))
        except Exception:
            t = 0
        if t == wanted:
            out.append(r)
    return out


def fetch_all_pages(client: CyberCityClient, task_id: str, start_utc: str, end_utc: str, page_size: int) -> list[dict[str, Any]]:
    page = 1
    total = None
    all_rows: list[dict[str, Any]] = []

    # Task evidence co the xu ly bat dong bo.
    # Neu goi page qua som se nhan pageData rong du task chua xong.
    # Poll trang 1 toi khi process=100 hoac co data.
    warmup_try = 0
    while True:
        warmup_try += 1
        payload = {
            "page": 1,
            "pageSize": page_size,
            "orderDirection": "1",
            "startTime": start_utc,
            "endTime": end_utc,
        }
        j = client._post(f"/brms/api/v1.4/evidence/file/page/{task_id}", json=payload)
        if j.get("code") != 1000:
            raise RuntimeError(f"Warmup page fetch failed: {j}")

        data = j.get("data") or {}
        process = data.get("process")
        total_count_raw = str(data.get("totalCount", "0"))
        try:
            warmup_total = int(total_count_raw)
        except Exception:
            warmup_total = 0
        warmup_items = data.get("pageData") or []

        if warmup_items:
            break

        # Neu server da bao xong ma van khong co data -> ket luan rong
        if str(process) in ("100", "100.0") or warmup_total == 0:
            if warmup_try > 1:
                log(f"  - Task warmup done: process={process}, totalCount={warmup_total}")
            # de vong while chinh chay 1 lan va ket thuc gon
            break

        if warmup_try <= 30:
            log(f"  - Waiting task ready... try={warmup_try}, process={process}, totalCount={warmup_total}")
            import time
            time.sleep(2)
            continue

        # timeout warmup
        log(f"  - Warmup timeout, process={process}, totalCount={warmup_total}")
        break

    while True:
        payload = {
            "page": page,
            "pageSize": page_size,
            "orderDirection": "1",
            "startTime": start_utc,
            "endTime": end_utc,
        }
        j = client._post(f"/brms/api/v1.4/evidence/file/page/{task_id}", json=payload)
        if j.get("code") != 1000:
            raise RuntimeError(f"Page fetch failed at page={page}: {j}")

        data = j.get("data") or {}
        if total is None:
            try:
                total = int(str(data.get("totalCount", "0")))
            except Exception:
                total = 0

        items = data.get("pageData") or []
        if not items:
            break

        all_rows.extend(items)
        log(f"  - Page {page}: +{len(items)} (total so far {len(all_rows)}/{total})")

        if len(all_rows) >= total:
            break
        page += 1

    return all_rows


def normalize_storage_path(file_url: str) -> str:
    p = (file_url or "").strip()
    if not p:
        return ""
    if p.startswith("http://") or p.startswith("https://"):
        return p
    if not p.startswith("/"):
        p = "/" + p
    return p


def build_candidate_urls(host: str, port: int, file_url: str, credential: str) -> list[str]:
    file_url = normalize_storage_path(file_url)
    if not file_url:
        return []

    if file_url.startswith("http://") or file_url.startswith("https://"):
        base = file_url
    else:
        if port == 443:
            base = f"https://{host}{file_url}"
        else:
            base = f"https://{host}:{port}{file_url}"

    token_q = quote(credential, safe="")
    sep = "&" if "?" in base else "?"

    return [
        f"{base}{sep}token={token_q}",
        f"{base}{sep}credential={token_q}",
        base,
    ]


def safe_filename(name: str) -> str:
    bad = '<>:"/\\|?*'
    out = "".join("_" if c in bad else c for c in (name or ""))
    return out.strip() or "unnamed.bin"


def safe_folder(name: str) -> str:
    bad = '<>:"/\\|?*'
    out = "".join("_" if c in bad else c for c in (name or ""))
    out = out.strip().strip(".")
    return out or "unknown"


def extract_ymd(item: dict[str, Any]) -> tuple[str, str, str]:
    file_name = str(item.get("fileName") or "")
    m = re.match(r"^(\d{14})", file_name)
    if m:
        ymd = m.group(1)[:8]
        return ymd[:4], ymd[4:6], ymd[6:8]

    start_ms = str(item.get("fileStartTime") or "")
    try:
        ts = int(start_ms) / 1000.0
        dt = datetime.utcfromtimestamp(ts)
        return dt.strftime("%Y"), dt.strftime("%m"), dt.strftime("%d")
    except Exception:
        return "unknown", "unknown", "unknown"


def extract_date_hour(item: dict[str, Any], tz_hours: int) -> tuple[str, str]:
    """Return local date folder yyyy-mm-dd and hour folder HH."""
    file_name = str(item.get("fileName") or "")
    m = re.match(r"^(\d{14})", file_name)
    if m:
        ts14 = m.group(1)
        yyyy, mm, dd, hh = ts14[0:4], ts14[4:6], ts14[6:8], ts14[8:10]
        return f"{yyyy}-{mm}-{dd}", hh

    start_ms = str(item.get("fileStartTime") or "")
    try:
        ts = int(start_ms) / 1000.0
        tz = timezone(timedelta(hours=tz_hours))
        dt_local = datetime.fromtimestamp(ts, tz=timezone.utc).astimezone(tz)
        return dt_local.strftime("%Y-%m-%d"), dt_local.strftime("%H")
    except Exception:
        return "unknown-date", "unknown-hour"


def build_output_rel_dir(item: dict[str, Any], tz_hours: int, folder_pattern: str) -> Path:
    date_folder, hour_folder = extract_date_hour(item, tz_hours)
    date_parts = date_folder.split("-")
    if len(date_parts) == 3:
        yyyy, mm, dd = date_parts
    else:
        yyyy, mm, dd = "unknown", "unknown", "unknown"

    device_code = safe_folder(str(item.get("deviceCode") or "unknown"))
    device_name = safe_folder(str(item.get("deviceName") or "unknown"))
    file_name = safe_filename(str(item.get("fileName") or "unnamed.bin"))
    raw_file_type = str(item.get("fileType") or "")
    file_type = {"1": "video", "2": "audio", "3": "image"}.get(raw_file_type, raw_file_type or "unknown")

    variables = {
        "date": date_folder,
        "yyyy": yyyy,
        "mm": mm,
        "dd": dd,
        "hour": hour_folder,
        "device_code": device_code,
        "device_name": device_name,
        "device": safe_folder(f"{device_code}_{device_name}"),
        "file_name": file_name,
        "file_type": file_type,
    }

    pattern = (folder_pattern or DEFAULT_FOLDER_PATTERN).strip()
    if not pattern:
        pattern = DEFAULT_FOLDER_PATTERN

    try:
        rendered = pattern.format(**variables)
    except KeyError as e:
        raise ValueError(f"Unknown folder pattern variable: {e.args[0]}") from e

    parts = [safe_folder(part) for part in rendered.replace("\\", "/").split("/") if part and part not in (".", "..")]
    if not parts:
        parts = [safe_folder(date_folder), safe_folder(f"{device_code}_{device_name}")]
    return Path(*parts)


def fetch_detail(client: CyberCityClient, item: dict[str, Any]) -> dict[str, Any] | None:
    file_auto_id = str(item.get("id") or "")
    start_time = item.get("fileStartTime")
    if not file_auto_id or start_time in (None, ""):
        return None

    payload = {
        "fileAutoId": file_auto_id,
        "fileStartTime": int(start_time),
        "operatePageType": 0,
        "fileUserId": item.get("userId"),
        "fileUserGroupId": item.get("userGroupId") or "",
        "auditLogType": 0,
    }

    try:
        j = client._post("/brms/api/v1.4/evidence/file/detail", json=payload)
        if j.get("code") != 1000:
            return None
        return j.get("data") or None
    except Exception:
        return None


def enrich_rows_with_detail(
    client: CyberCityClient,
    rows: list[dict[str, Any]],
    device_name_map: dict[str, str],
) -> tuple[list[dict[str, Any]], int]:
    fixed = 0
    for i, r in enumerate(rows):
        dc = str(r.get("deviceCode") or "")
        if dc and not r.get("deviceName"):
            r["deviceName"] = device_name_map.get(dc, "")

        need_detail = not str(r.get("fileUrl") or "").strip()
        if need_detail:
            d = fetch_detail(client, r)
            if d:
                for k in [
                    "fileUrl",
                    "fileName",
                    "deviceName",
                    "deviceCode",
                    "fileId",
                    "fileType",
                    "fileStartTime",
                    "fileEndTime",
                    "fileTimeLength",
                    "ssId",
                    "accessType",
                ]:
                    if d.get(k) not in (None, ""):
                        r[k] = d.get(k)
                fixed += 1

        if (i + 1) % 100 == 0:
            log(f"  - Detail enrich progress {i+1}/{len(rows)} (fixed={fixed})")

    return rows, fixed


def download_one(
    host: str,
    port: int,
    token: str,
    credential: str,
    item: dict[str, Any],
    out_dir: Path,
    skip_existing: bool,
    tz_hours: int,
    folder_pattern: str = DEFAULT_FOLDER_PATTERN,
    progress: "ProgressTracker | None" = None,
    stop_event: Event | None = None,
) -> dict[str, Any]:
    file_id = str(item.get("fileId", ""))
    file_auto_id = str(item.get("id", ""))
    file_name = safe_filename(str(item.get("fileName", "")))
    file_url = str(item.get("fileUrl", ""))
    file_type = str(item.get("fileType") or "")
    device_code = str(item.get("deviceCode") or "unknown")
    device_name = safe_folder(str(item.get("deviceName") or "unknown"))

    unique_key = f"{file_auto_id}|{file_id}|{file_name}"

    if stop_event and stop_event.is_set():
        return {"fileId": file_id, "fileName": file_name, "status": "CANCEL", "message": "cancelled"}

    if progress:
        progress.mark_start(unique_key, file_name)

    if not file_url:
        if progress:
            progress.mark_done(unique_key)
        return {"fileId": file_id, "fileName": file_name, "status": "FAIL", "message": "empty fileUrl"}

    target_dir = out_dir / build_output_rel_dir(item, tz_hours, folder_pattern)
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / file_name
    part_target = target.with_suffix(target.suffix + ".part")

    expected_size = 0
    try:
        expected_size = int(str(item.get("fileLength") or "0"))
    except Exception:
        expected_size = 0

    is_video = False
    try:
        is_video = int(file_type) == 1
    except Exception:
        is_video = file_name.lower().endswith(".mp4")

    # Thong nhat logic skip:
    # - Neu file cung ten da ton tai:
    #   + video  -> ffprobe pass => SKIP
    #   + video  -> ffprobe fail => xoa va tai lai
    #   + non-video -> neu expected_size > 0 va size khop => SKIP, nguoc lai tai lai
    # - Neu la .dav, kiem tra ca file .mp4 da convert chua
    mp4_target = None
    if target.suffix.lower() == ".dav":
        mp4_name = target.stem + ".mp4"
        mp4_target = target.parent / mp4_name
        if mp4_target.exists() and mp4_target.stat().st_size > 0:
            ok_play, reason = verify_video_playable(mp4_target)
            if ok_play:
                if progress:
                    progress.mark_done(unique_key)
                return {
                    "fileId": file_id,
                    "fileName": mp4_name,
                    "status": "SKIP",
                    "message": "exists_mp4_converted",
                    "localPath": str(mp4_target),
                }

    if skip_existing and target.exists() and target.stat().st_size > 0:
        if is_video:
            ok_play, reason = verify_video_playable(target)
            if ok_play:
                if progress:
                    progress.mark_done(unique_key)
                return {
                    "fileId": file_id,
                    "fileName": file_name,
                    "status": "SKIP",
                    "message": "exists_ffprobe_ok",
                    "localPath": str(target),
                }
            # ffprobe fail -> xoa de tai lai
            try:
                target.unlink()
            except Exception:
                pass
        else:
            if expected_size > 0 and target.stat().st_size == expected_size:
                if progress:
                    progress.mark_done(unique_key)
                return {
                    "fileId": file_id,
                    "fileName": file_name,
                    "status": "SKIP",
                    "message": "exists_exact_size",
                    "localPath": str(target),
                }
            # non-video size mismatch -> tai lai
            try:
                target.unlink()
            except Exception:
                pass

    if part_target.exists():
        try:
            part_target.unlink()
        except Exception:
            pass

    sess = requests.Session()
    sess.verify = False

    urls = build_candidate_urls(host, port, file_url, credential)
    headers_variants = [
        {},
        {"X-Subject-Token": token},
    ]

    last_msg = ""
    for u in urls:
        for hdr in headers_variants:
            try:
                r = sess.get(u, headers=hdr, timeout=30, verify=False, stream=True, allow_redirects=True)
                ctype = (r.headers.get("Content-Type") or "").lower()
                if expected_size <= 0:
                    try:
                        expected_size = int(r.headers.get("Content-Length") or "0")
                    except Exception:
                        expected_size = 0
                if r.status_code == 200 and (
                    "video" in ctype or "audio" in ctype or "image" in ctype or "octet-stream" in ctype
                ):
                    total_bytes = 0
                    try:
                        total_bytes = int(r.headers.get("Content-Length") or "0")
                    except Exception:
                        total_bytes = 0
                    downloaded = 0
                    if part_target.exists():
                        try:
                            part_target.unlink()
                        except Exception:
                            pass

                    with open(part_target, "wb") as f:
                        for chunk in r.iter_content(chunk_size=1024 * 256):
                            if stop_event and stop_event.is_set():
                                if progress:
                                    progress.mark_done(unique_key)
                                try:
                                    f.close()
                                except Exception:
                                    pass
                                try:
                                    if part_target.exists():
                                        part_target.unlink()
                                except Exception:
                                    pass
                                return {
                                    "fileId": file_id,
                                    "fileName": file_name,
                                    "status": "CANCEL",
                                    "message": "cancelled during write",
                                }
                            if chunk:
                                f.write(chunk)
                                downloaded += len(chunk)
                                if progress and hasattr(progress, "update_bytes"):
                                    try:
                                        progress.update_bytes(unique_key, downloaded, total_bytes)
                                    except Exception:
                                        pass
                    # Rename atomically when complete
                    try:
                        if target.exists():
                            target.unlink()
                    except Exception:
                        pass
                    part_target.rename(target)

                    if target.exists() and target.stat().st_size > 0:
                        if is_video:
                            ok_play, reason = verify_video_playable(target)
                            if not ok_play:
                                try:
                                    target.unlink()
                                except Exception:
                                    pass
                                last_msg = f"video_not_playable:{reason}"
                                continue

                        # Convert .dav to .mp4 if needed
                        final_path = target
                        if target.suffix.lower() == ".dav":
                            mp4_name = target.stem + ".mp4"
                            mp4_target = target.parent / mp4_name
                            log(f"  - Converting .dav to .mp4: {target.name} -> {mp4_name}")
                            ok_conv, conv_msg = convert_to_mp4(target, mp4_target)
                            if ok_conv and mp4_target.exists() and mp4_target.stat().st_size > 0:
                                try:
                                    target.unlink()
                                except Exception:
                                    pass
                                final_path = mp4_target
                                file_name = mp4_name
                                log(f"  - Convert OK: {mp4_name}")
                            else:
                                log(f"  - Convert FAILED: {conv_msg}, keeping original .dav")
                                final_path = target

                        if progress:
                            progress.mark_done(unique_key)
                        return {
                            "fileId": file_id,
                            "fileName": file_name,
                            "status": "SUCCESS",
                            "message": f"saved {final_path.name}",
                            "size": final_path.stat().st_size,
                            "url": r.url,
                            "localPath": str(final_path),
                            "deviceCode": device_code,
                            "deviceName": device_name,
                        }
                else:
                    body = ""
                    try:
                        body = r.text[:180].replace("\n", " ")
                    except Exception:
                        body = "(binary)"
                    last_msg = f"HTTP {r.status_code}, ctype={ctype}, body={body}"
            except Exception as e:
                last_msg = str(e)

    if progress:
        progress.mark_done(unique_key)
    try:
        if part_target.exists():
            part_target.unlink()
    except Exception:
        pass
    return {"fileId": file_id, "fileName": file_name, "status": "FAIL", "message": last_msg}


class ProgressTracker:
    def __init__(self, total: int):
        self.total = max(0, total)
        self.done = 0
        self.ok = 0
        self.fail = 0
        self.skip = 0
        self.cancel = 0
        self.active: dict[str, str] = {}
        self.lock = Lock()
        self.stop_evt = Event()
        self.start_ts = time.time()

    def mark_start(self, key: str, name: str) -> None:
        with self.lock:
            self.active[key] = name

    def mark_done(self, key: str) -> None:
        with self.lock:
            self.active.pop(key, None)

    def update_result(self, status: str) -> None:
        with self.lock:
            self.done += 1
            if status == "SUCCESS":
                self.ok += 1
            elif status == "SKIP":
                self.skip += 1
            elif status == "CANCEL":
                self.cancel += 1
            else:
                self.fail += 1

    def snapshot_line(self) -> str:
        with self.lock:
            done = self.done
            ok = self.ok
            skip = self.skip
            fail = self.fail
            cancel = self.cancel
            active_names = list(self.active.values())

        pct = (done * 100.0 / self.total) if self.total else 100.0
        elapsed = max(0.001, time.time() - self.start_ts)
        rate = done / elapsed
        remain = max(0, self.total - done)
        eta_sec = int(remain / rate) if rate > 0 else -1
        eta_txt = f"{eta_sec}s" if eta_sec >= 0 else "n/a"

        if active_names:
            tail = ", ".join(active_names[:3])
            if len(active_names) > 3:
                tail += f" ...(+{len(active_names)-3})"
        else:
            tail = "idle"

        return (
            f"[DL] {done}/{self.total} ({pct:.1f}%)"
            f" OK={ok} SKIP={skip} FAIL={fail} CANCEL={cancel}"
            f" | active={len(active_names)} | {tail}"
            f" | {rate:.2f} file/s ETA={eta_txt}"
        )

    def start_renderer(self) -> Thread:
        def loop() -> None:
            while not self.stop_evt.wait(0.7):
                print("\r" + self.snapshot_line() + " " * 8, end="", flush=True)
            print("\r" + self.snapshot_line() + " " * 8)

        t = Thread(target=loop, daemon=True)
        t.start()
        return t

    def stop_renderer(self) -> None:
        self.stop_evt.set()


def write_metadata_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = [
        "id",
        "fileId",
        "fileName",
        "fileType",
        "fileUrl",
        "deviceCode",
        "deviceName",
        "fileStartTime",
        "fileEndTime",
        "fileTimeLength",
        "accessType",
        "ssId",
        "rtspUrl",
    ]
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            out = {k: r.get(k, "") for k in fields}
            w.writerow(out)


def write_download_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = ["fileId", "fileName", "deviceCode", "deviceName", "status", "size", "message", "url", "localPath"]
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})


def main() -> None:
    args = parse_args()

    if args.date:
        start_utc, end_utc = local_date_to_utc_range(args.date, args.tz)
        out_tag = args.date
    else:
        if not args.date_to:
            raise SystemExit("--to is required when using --from")
        start_utc, end_utc = date_range_to_utc(args.date_from, args.date_to, args.tz)
        out_tag = f"{args.date_from}_to_{args.date_to}"

    # Clamp page-size theo gioi han API evidence
    requested_page_size = args.page_size
    effective_page_size = max(1, min(20, requested_page_size))
    if effective_page_size != requested_page_size:
        log(f"[!] page-size {requested_page_size} out of range, auto set to {effective_page_size}")

    root_out = Path(args.out) / out_tag
    # Keep run-level CSV outputs grouped by requested date/range, but store
    # downloaded files under a shared files/yyyy-mm-dd/device tree.
    files_out = Path(args.out) / "files"
    root_out.mkdir(parents=True, exist_ok=True)
    files_out.mkdir(parents=True, exist_ok=True)

    log("=" * 64)
    log("Export Evidence By Date")
    log("=" * 64)
    log(f"Host      : {args.host}:{args.port}")
    log(f"Date UTC  : {start_utc} -> {end_utc}")
    log(f"Output    : {root_out.resolve()}")
    log(f"Files dir  : {files_out.resolve()}")
    log(f"Pattern   : {args.folder_pattern}")
    log(f"File type : {args.file_type}")

    client = CyberCityClient(args.host, port=args.port, verify_ssl=False)
    try:
        log("[*] Login...")
        info = client.login_or_kick(args.user, args.password, args.mac)
        client.start_keepalive()

        log("[*] Loading devices...")
        devs = client.get_devices(categories=None, online_only=False)
        all_device_codes = [d.code for d in devs if d.code]
        device_name_map = {d.code: d.name for d in devs if d.code}

        selected_codes = [x.strip() for x in str(args.device_codes or "").split(",") if x.strip()]
        if selected_codes:
            selected_set = set(selected_codes)
            device_codes = [c for c in all_device_codes if c in selected_set]
            missing = [c for c in selected_codes if c not in set(all_device_codes)]
            log(f"  - Selected devices: {len(device_codes)}")
            if missing:
                log(f"  - Missing device codes ignored: {', '.join(missing[:20])}")
        else:
            device_codes = all_device_codes
            log(f"  - Total devices: {len(device_codes)}")

        if not device_codes:
            raise SystemExit("No device codes to process.")

        log("[*] Creating evidence task...")
        task_id = create_task(
            client,
            device_codes,
            start_utc,
            end_utc,
            effective_page_size,
            args.file_type,
        )
        log(f"  - taskId: {task_id}")

        log("[*] Fetching all pages...")
        rows = fetch_all_pages(client, task_id, start_utc, end_utc, effective_page_size)
        log(f"  - Total evidence rows: {len(rows)}")

        log("[*] Enrich missing fields (fileUrl/deviceName) via detail API...")
        rows, fixed = enrich_rows_with_detail(client, rows, device_name_map)
        log(f"  - Detail enriched rows: {fixed}")

        before_filter = len(rows)
        rows = apply_file_type_filter(rows, args.file_type)
        log(f"  - Rows after type filter: {len(rows)}/{before_filter}")

        metadata_csv = root_out / "metadata.csv"
        write_metadata_csv(metadata_csv, rows)
        log(f"[+] Metadata saved: {metadata_csv}")

        if args.no_download:
            log("[*] --no-download enabled, stop after metadata export.")
            return

        log(f"[*] Downloading files with {args.workers} workers...")
        results: list[dict[str, Any]] = []
        total_jobs = len(rows)
        tracker = ProgressTracker(total_jobs)
        renderer = tracker.start_renderer()
        stop_event = Event()

        def _on_sigint(signum, frame):  # type: ignore[no-redef]
            stop_event.set()

        old_sigint = signal.getsignal(signal.SIGINT)
        signal.signal(signal.SIGINT, _on_sigint)

        ex = ThreadPoolExecutor(max_workers=max(1, args.workers))
        futs = [
            ex.submit(
                download_one,
                args.host,
                args.port,
                info.token,
                info.credential,
                row,
                files_out,
                args.skip_existing,
                args.tz,
                args.folder_pattern,
                tracker,
                stop_event,
            )
            for row in rows
        ]
        pending = set(futs)

        try:
            while pending:
                done, pending = wait(pending, timeout=0.5, return_when=FIRST_COMPLETED)
                for fut in done:
                    try:
                        r = fut.result()
                    except Exception as e:
                        r = {"fileId": "", "fileName": "", "status": "FAIL", "message": str(e)}
                    results.append(r)
                    tracker.update_result(str(r.get("status") or "FAIL"))

                if stop_event.is_set():
                    log("\n[!] Ctrl+C received. Stopping downloads gracefully...")
                    for f in list(pending):
                        f.cancel()
                    ex.shutdown(wait=False, cancel_futures=True)
                    result_csv = root_out / "download_result_partial.csv"
                    write_download_csv(result_csv, results)
                    log(f"[+] Partial download results saved: {result_csv}")
                    raise SystemExit(130)
        finally:
            ex.shutdown(wait=True, cancel_futures=False)
            tracker.stop_renderer()
            renderer.join(timeout=1)
            signal.signal(signal.SIGINT, old_sigint)

        result_csv = root_out / "download_result.csv"
        write_download_csv(result_csv, results)
        log(f"[+] Download results saved: {result_csv}")
        log(f"[+] Summary: OK={tracker.ok}, SKIP={tracker.skip}, FAIL={tracker.fail}, CANCEL={tracker.cancel}")

    except LoginError as e:
        raise SystemExit(f"Login failed: {e}")
    finally:
        try:
            client.logout()
        except Exception:
            pass


if __name__ == "__main__":
    main()
