# -*- coding: utf-8 -*-
"""
CyberCity Restream Server - Main Entry Point
Khoi dong MediaMTX va FastAPI server
"""
import sys
import os
import json
import time
import signal
import subprocess
import threading
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

BASE_DIR = Path(__file__).parent
config_path = BASE_DIR / 'config.json'

with open(config_path, 'r', encoding='utf-8') as f:
    config = json.load(f)

mediamtx_process = None
shutdown_event = threading.Event()


def start_mediamtx():
    """Khoi dong MediaMTX server"""
    global mediamtx_process

    exe_path = BASE_DIR / config['mediamtx']['exe_path']
    if not exe_path.exists():
        print('[-] Khong tim thay MediaMTX tai: ' + str(exe_path))
        print('    Vui long tai tu: https://github.com/bluenviron/mediamtx/releases')
        print('    Giai nen vao thu muc mediamtx/')
        return False

    yml_path = BASE_DIR / 'mediamtx' / 'mediamtx.yml'
    print('[*] Dang khoi dong MediaMTX...')
    try:
        flags = 0
        if os.name == 'nt':
            flags = subprocess.CREATE_NO_WINDOW
        
        mediamtx_process = subprocess.Popen(
            [str(exe_path), str(yml_path)],
            cwd=str(BASE_DIR / 'mediamtx'),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            creationflags=flags,
        )
        # Kiem tra process co chay khong (doi 3s)
        time.sleep(3)
        if mediamtx_process.poll() is not None:
            out, _ = mediamtx_process.communicate()
            print('[-] MediaMTX khoi dong that bai:')
            print(out.decode('utf-8', errors='replace')[:500])
            return False

        rtsp_port = str(config['mediamtx']['rtsp_port'])
        api_url = config['mediamtx']['api_url']
        pid = str(mediamtx_process.pid)
        print('[+] MediaMTX da khoi dong (PID: ' + pid + ')')
        print('    RTSP: rtsp://localhost:' + rtsp_port)
        print('    API:  ' + api_url)
        return True
    except Exception as e:
        print('[-] Loi khoi dong MediaMTX: ' + str(e))
        return False


def stop_mediamtx():
    """Dung MediaMTX server"""
    global mediamtx_process
    if mediamtx_process and mediamtx_process.poll() is None:
        print('\n[*] Dang dung MediaMTX...')
        try:
            mediamtx_process.terminate()
            mediamtx_process.wait(timeout=5)
        except Exception:
            try:
                mediamtx_process.kill()
            except Exception:
                pass
        print('[+] MediaMTX da dung.')


def signal_handler(sig, frame):
    """Xu ly Ctrl+C"""
    print('\n[*] Nhan duoc tin hieu dung...')
    shutdown_event.set()


def main():
    print('=' * 60)
    print('CyberCity Restream Server')
    print('=' * 60)
    print('Config: ' + str(config_path))
    server_host = config['server']['host']
    server_port = str(config['server']['port'])
    print('Server se chay tai: http://' + server_host + ':' + server_port)
    print('Web UI: http://localhost:' + server_port + '/ui/')
    print('=' * 60)
    print()

    # Khoi dong MediaMTX
    if not start_mediamtx():
        print('[-] Khong the khoi dong MediaMTX. Thoat.')
        sys.exit(1)

    # Dang ky signal handler
    signal.signal(signal.SIGINT, signal_handler)
    if hasattr(signal, 'SIGTERM'):
        signal.signal(signal.SIGTERM, signal_handler)

    # Chay FastAPI server
    import uvicorn
    server_config = config['server']

    print('[*] Dang khoi dong API server...')
    print('[*] Nhan Ctrl+C de dung.')
    print()

    try:
        uvicorn.run(
            'api:app',
            host=server_config['host'],
            port=server_config['port'],
            log_level='info',
        )
    except KeyboardInterrupt:
        pass
    finally:
        stop_mediamtx()
        print('[*] Tam biet!')


if __name__ == '__main__':
    main()
